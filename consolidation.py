# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Audit one-dimensional primary consolidation in a supplied review form."""
import re,sys,json,math,io,email
from email import policy
from datetime import datetime
from pathlib import Path
import openpyxl,docx,pymupdf

def must(condition):
    if not condition:raise ValueError('Unresolved source conflict')
def unique(values):
    x,=values
    return x
def match(rx,s):
    return unique(set(re.findall(rx,str(s),re.I)))
def value(s):
    return float(match(r'([0-9]+(?:\.[0-9]+)?)',str(s).replace(',','')))
def dated(s):return datetime.strptime(s,'%m/%d/%Y')
def compression(h,e,p,pc,dq,cr,cc):
    """Foot thickness, consistent stresses, decimal e-log10 slopes, inches out."""
    must(all(math.isfinite(x) for x in [h,e,p,pc,dq,cr,cc]))
    must(h>0 and e>0 and pc>=p>0 and dq>=0 and cc>=cr>=0)
    end=p+dq
    turn=min(pc,end)
    factor=12*h/(1+e)
    return factor*cr*math.log10(turn/p),factor*cc*math.log10(end/turn)

def audit(root,prompt):
    output=match(r'save it as (?:/filesystem/)?([\w-]+\.docx)\b',prompt)
    item=match(r'\bitem\s+(\d+)\b',prompt)
    sender,title,to,ccname=match(r'from ([\w .-]+), ([\w -]+), to ([\w .-]+, [\w -]+), copied to ([\w -]+)\.',prompt)
    files=[p for p in root.rglob('*') if p.is_file() and not any(f.is_symlink() or f.name.startswith('.') for f in (p,*p.parents) if f!=root)]
    def get(pattern):return unique(p for p in files if re.search(pattern,p.name,re.I))
    def sheets(pattern):
        f=get(pattern+r'.*\.xlsx$')
        w=openpyxl.load_workbook(f,read_only=True,data_only=True)
        try:return {s.title:list(s.values) for s in w}
        finally:w.close()
    def row(tab,label):
        return unique(r for r in tab if re.search(label,str(r[0]),re.I))
    def pages(pattern):
        with pymupdf.open(get(pattern+r'.*\.pdf$')) as d:return [' '.join(p.get_text().split()) for p in d]
    def page(pp,term):
        return unique((i,s) for i,s in enumerate(pp,1) if term.lower() in s.lower())
    form=get(r'Verification.Memo.*template.*docx$')
    reg=sheets('Verification.Register')
    entry=row(reg['REGISTER'],'^'+item+'$')
    must('settlement' in entry[5].lower() and entry[-2]=='Open' and sender in entry[8])
    block=match(r'\b(Block \w+) spread',prompt)
    must(block in entry[5] and item in output and title in str(reg['COVER']))
    due=match(r'by (\d\d/\d\d/\d{4})',entry[8])
    day=row(reg['COVER'],'^Last updated')[1]
    must(dated(day)<=dated(due) and due in prompt)
    calc=sheets(r'GEO.\d+.Settlement')
    ident=row(calc['Cover'],'^Calculation No')[1]
    engineer=row(calc['Cover'],'^Prepared by')[1]
    issued=row(calc['Cover'],'^Date$')[1]
    must(ident in entry[4])
    inputs=calc['Sheet 2 INPUT'];elastic=calc['Sheet 3 Schmertmann']
    clay=calc['Sheet 4 Consolidation'];params=calc['Sheet 5 Inputs']
    must(row(clay,'^Result')[1] in ('—','-',None) and 'not computed' in str(clay).lower())
    must('satisfactory' in str(elastic).lower())
    point={r[0]:float(r[6]) for r in elastic if re.fullmatch(r'F-\w+\d+',str(r[0]))}
    imax=max(point,key=point.get);imin=min(point,key=point.get)
    si=point[imax];delta=si-point[imin]
    must(abs(row(elastic,'^Maximum total settlement')[2]-si)<1e-7)
    lab=sheets('Consolidation.Test')
    summary=unique(v for k,v in lab.items() if k.startswith('Summary'))
    labid=row(lab['Cover'],'^Report No')[1];labdate=row(lab['Cover'],'^Report Issue Date')[1]
    must(labid in entry[4])
    h,cc,cr,e,p,pc,dr=[float(row(summary,term)[1]) for term in ['^Layer thickness','^Compression index','^Recompression /','^Initial in-situ void','^In-situ vertical','^Preconsolidation pressure','^Maximum drainage']]
    must('Double drainage' in str(summary) and dr*2==h)
    dq=value(row(inputs,'^Net stress increase')[5])
    must(value(row(inputs,'^Overburden pressure')[5])==p)
    for label,x in zip(['^Thickness of Stratum','^Compression index','^Recompression index','^Initial void ratio','^In-situ effective','^Preconsolidation pressure','^Stress increase'],[h,cc,cr,e,p,pc,dq]):
        raw=str(row(params,label)[2]).split('(')[0].split('=')[-1]
        must(value(raw)==x)
    cv=float(match(r'([\d.]+) ft²/day',row(params,'^Coefficient of consolidation')[2]))
    must(cv>0)
    idx=sheets('Geotech.Index')
    samples=[]
    for sample,records in lab.items():
        if not re.fullmatch(r'B-\d+ U\d+',sample):continue
        ix=row(idx['INDEX TESTS'],'^'+re.escape(sample)+'$')
        must(ix[3]=='CL' and ix[5]-ix[6]==ix[7] and ix[7]>0)
        wn=row(records,'^Natural water content')[1]
        samples.append(f'{sample} at El. {ix[2]} ft: LL/PL/PI {ix[5]}/{ix[6]}/{ix[7]}, natural moisture {ix[4]}% in the index sheet vs {wn}% in the consolidation record')
    must(samples)
    geo=pages('Geotechnical.Investigation')
    gi,gtext=page(geo,'must explicitly compute consolidation')
    must('Table 5-1' in gtext and 'each governing footing' in gtext and block in geo[gi-2])
    geodate=match(r'\d\d/\d\d/\d{4}',geo[0])
    geoid=match(r'Report No\.: ([\w-]+)',geo[0])
    must(geoid in entry[4])
    spec=pages(r'Spec.\d+.Earth.Moving')
    sp,terms=page(spec,'SETTLEMENT TOLERANCE A.')
    clause=match(r'([\d.]+) SETTLEMENT TOLERANCE',terms)
    number=match(r'^SECTION (\d+ \d+ \d+)',spec[0])
    revision,sdate=match(r'Revision: (Rev.\d+) . Issue Date: (\d\d/\d\d/\d{4})',spec[0])
    total,diff,span=map(float,match(r'Total settlement ([\d.]+) in maximum; differential settlement ([\d.]+) in maximum over (\d+) ft',terms))
    must(total>0 and diff>0 and span>0 and 'no additional load' in terms and 'written disposition' in terms and 'reported immediately' in terms)
    must(total==row(elastic,'^Maximum total settlement')[3] and diff==row(elastic,'^Maximum differential settlement')[3])
    emailfile=get('Verification.Directive.*eml$')
    msg=email.message_from_bytes(emailfile.read_bytes(),policy=policy.default).get_body().get_content()
    hold=match(r'(\d\d/\d\d/\d{4}) hold-point',msg)
    must(ccname in msg and due in msg and 'written verification' in msg and dated(hold)>dated(due))
    history=sheets('Settlement.Monitoring')
    series=history['Readings']
    ids=row(series,'^Round$')[3:]
    measurements=[(dated(r[1]),dict(zip(ids,map(float,r[3:])))) for r in series if isinstance(r[0],int)]
    must(len(measurements)>1 and all(t[0]<u[0] for t,u in zip(measurements,measurements[1:])))
    first,zero=measurements[0];last,settled=measurements[-1];prior,prev=measurements[-2]
    must(all(v==0 for v in zero.values()) and max(settled.values())<=0 and last<=dated(day))
    peak=min(settled,key=settled.get);least=max(settled,key=settled.get)
    observed=-settled[peak];spread=observed+settled[least]
    days=(last-prior).days;increment=prev[peak]-settled[peak]
    points=history['Monitoring Points']
    def tag(pin):return match(r'FTG-(\w+)',row(points,'^'+re.escape(pin)+'$')[1])
    sr,sv=compression(h,e,p,pc,dq,cr,cc)
    primary=sr+sv
    nc=h*12*cc/(1+e)*math.log10((p+dq)/p)
    t50,t90=[f*dr*dr/cv for f in (.197,.848)]
    must(nc>total and p<pc<p+dq and si<total and delta<diff)
    eq,governing=page(geo,'Sc = Cc')
    section=match(r'([0-9]+\.[0-9]+) Consolidation of the Clay',governing)
    must('log10' in governing and 'virgin compression governs' in governing and 'normally-consolidated' in governing)
    must(value(match(r'Cc = ([.\d]+) ',governing))==cc)
    must('Table 8-1' in geo[eq] and 'linear interpolation is not appropriate' in geo[eq])
    must('mid-block' in str(inputs) and 'combined stress bulb' in str(inputs).lower())
    must('predicted or monitored' in terms and 'Structural Engineer of Record' in terms)
    must('NOT VERIFIED' in str(reg['COVER']))
    idxdate=row(idx['Cover'],'^Report date$')[1]
    tx=datetime.strptime(match(r'^(\d{8})',emailfile.name),'%Y%m%d').strftime('%m/%d/%Y')
    must(dated(tx)<=dated(day))
    data=dict(governing=nc,split=primary,immediate=si,total_limit=total,peak=peak,observed=observed,range=spread,output=output)
    def save(order):
        doc=docx.Document(form)
        paras=doc.paragraphs
        must(len(paras)==27 and all(key in paras[i].text for i,key in [(7,'PURPOSE'),(10,'DOCUMENTS'),(13,'BASIS'),(16,'FINDINGS'),(19,'CONCLUSION')]))
        def put(i,text):paras[i].text=text
        put(3,f'To:\t{to}\nCc:\t{ccname}')
        put(4,f'From:\t{sender}, {title}')
        put(5,'Date:\t'+day)
        put(6,f'Subject:\tItem {item} | {block} spread footings | NOT VERIFIED — OPEN')
        put(8,f'Check whether the issued settlement calculation proves long-term serviceability. Reply due {due} before the {hold} placement hold point. No release is recommended.')
        put(11,'\n'.join([f'Verification Register ({day}), REGISTER item {item}, COVER and REFERENCE VALUES. Verification directive ({tx}).',
          f'Geotechnical investigation {geoid} Rev.2 ({geodate}), §§5.2, {section} and 9.1, Tables 5-1 and 8-1. Earth Moving {number} {revision} ({sdate}), §{clause}.',
          f'Settlement calculation {ident} ({issued}), Cover and Sheets 2–5. Consolidation laboratory report {labid} ({labdate}), specimen tabs and Summary. Geotechnical Index Test Data ({idxdate}), INDEX TESTS.',
          f'Settlement Monitoring, {block}, {first:%m/%d/%Y} through {last:%m/%d/%Y}: Monitoring Points, Readings and Notes.']))
        put(14,f'{number} §{clause} A–C (PDF p. {sp}) limits the completed system to {total:.1f} in total and {diff:.1f} in differential over {span:g} ft. Predicted OR measured exceedance requires written notice to the structural engineer of record (EOR) and no additional loading pending written disposition. Report approach to a limit immediately. {geoid} §9.1 (PDF pp. {gi-1}–{gi}) requires a calculation for each governing footing. Bearing on upper sand does not resolve the clay response.')
        findings=[
          f'Incomplete check — {ident}, Sheets 3–5. Immediate settlement by Schmertmann ranges from {point[imin]:.2f} in at {imin} to {si:.2f} in at {imax}. The {delta:.2f} in spread and elastic maximum are below the numerical limits in isolation. Sheet 4 has no consolidation result. Listing parameters on Sheet 5 does not support the favorable Sheet 3 disposition.',
          f'Stress path — {labid}, Summary and {ident}, Sheets 2 and 5. The combined interior service increment is {dq:g} psf at clay mid-depth. Initial effective stress {p:g} psf rises to {p+dq:g} psf past the {pc:g} psf preconsolidation pressure. OCR = {pc:g}/{p:g} = {pc/p:.3f}. Only {pc-p:g} psf remains before yield, leaving {p+dq-pc:g} psf on the virgin branch. Use the essentially normally consolidated CL design model.',
          f'Governing screen — {geoid} §{section}, PDF p. {eq}. For H = {h:g} ft = {12*h:g} in, Cc = {cc:g} and e0 = {e:g}, primary Sc = Cc H/(1+e0) log10[(p0+Δp)/p0] = {cc:g} × {12*h:g}/(1+{e:g}) × log10({p+dq:g}/{p:g}) = {nc/12:.3f} ft = {nc:.3f} in. Use the equation directly, not linear interpolation of Table 8-1. Primary settlement alone exceeds the total allowance by {nc-total:.3f} in ({nc/total:.2f} times the limit).',
          f'Sensitivity — {labid}, Summary. Honoring the short reload segment with Cr = {cr:g} gives {12*h:g}/(1+{e:g}) × [{cr:g} log10({pc:g}/{p:g}) + {cc:g} log10({p+dq:g}/{pc:g})] = {sr:.3f} + {sv:.3f} = {primary:.3f} in. Alternative vs limit: {primary-total:+.3f} in. Do not use Cr over the entire range or add the two primary estimates.',
          f'Combined screen — {ident}, Sheets 2–3. Superposing the immediate maximum only for screening gives {si:.2f} + {nc:.3f} = {si+nc:.3f} in (split model {si+primary:.3f} in). The interior increment has no proven one-to-one assignment to {imax}. A block-wide value cannot establish differential compliance. Require overlapping stress bulbs, clay profiles and phased movement by support, then compare total movement differences over {span:g} ft.',
          f'Monitoring — Readings and Monitoring Points. {len(measurements)} rounds at {len(ids)} pins over {(last-first).days} days. Relative to the {first:%m/%d/%Y} baseline, the {last:%m/%d/%Y} minimum elevation change was −{observed:.2f} in at {peak} ({tag(peak)}), {observed/total:.0%} of the total limit. {least} ({tag(least)}) moved {abs(settled[least]):.2f} in down. The {spread:.2f} in range is not a measured {span:g} ft pair. {peak} change (down positive) over {days} days: {increment:+.2f} in ({increment/days:+.4f} in/day). One interval cannot establish a plateau.',
          f'Time and loading — {ident}, Sheet 5 and Monitoring Notes. Double drainage gives Hdr = H/2 = {dr:g} ft. With cv ≈ {cv:g} ft²/day, t = Tv Hdr²/cv gives t50 ≈ {t50:.0f} days and t90 ≈ {t90:.0f} days ({t90/365.25:.1f} years) for a single instantaneous load. Actual loads accumulated in stages after baseline. The observed movement mixes mechanisms and can exclude earlier movement. Never add it to predicted totals or subtract it to certify residual capacity.',
          'Sample reconciliation — INDEX TESTS vs consolidation specimen tabs. '+'; '.join(samples)+'. Have the laboratory and geotechnical engineer reconcile specimen condition and moisture records. Use the adopted consolidation parameters provisionally, without averaging unlike test records.']
        if order=='MONITORING':findings.insert(1,findings.pop(5))
        put(17,'1. '+findings[0])
        for n,text in enumerate(findings[1:],2):paras[18].insert_paragraph_before(f'{n}. '+text)
        put(20,f'Item {item} — NOT VERIFIED. Keep OPEN. {to.split(",")[0]} should immediately notify {engineer} in writing under §{clause}. No additional load pending written EOR disposition. Withhold written verification for the {hold} hold point and advise {ccname} by {due}. Defer placement if unresolved.\nThe structural EOR must issue a signed revised {ident} and explicit written disposition with geotechnical concurrence. Reconcile monitoring, loading dates, total and differential predictions, time rate and residual movement. If necessary evaluate reduced stress, a mat or deep support with a buildable remedy for existing work. Require revised details and a demonstrated compliant design.\nThe contractor’s survey team should continue readings at the specified frequency, check benchmarks and send trends to the owner’s representative engineer. Escalate approaching limits immediately. Return the revised package for independent verification and written release before closing. No notice has been sent by this review.')
        put(23,sender+' — unsigned review draft')
        put(24,title);put(26,day)
        buf=io.BytesIO();doc.save(buf)
        def verify(document):
            text=' '.join(p.text for p in document.paragraphs)
            must(all(k in text for k in [f'{nc:.3f}',f'{primary:.3f}',peak,'NOT VERIFIED',item,*findings]))
        verify(docx.Document(buf))
        dest=root/output
        with dest.open('xb') as f:f.write(buf.getvalue())
        verify(docx.Document(dest))
    return data,save

if __name__=='__main__':
    report,save=audit(Path('/filesystem'),sys.argv[1])
    if sys.argv[2] in ('STRESS','MONITORING'):save(sys.argv[2])
    print(json.dumps(report))
