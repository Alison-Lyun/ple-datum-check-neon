# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Reconcile lift logs, laboratory curves, and point measurements.
Use the contract's own test method and thresholds. Never infer common
borrow provenance from a repeated laboratory report number.
"""
from decimal import Decimal as D
import json,re,sys,io,math,subprocess
from pathlib import Path
import openpyxl,docx

def one(items):
    item,=list(items)
    return item

def search(pattern,text):
    m=re.search(pattern,text,re.I)
    if not m:raise ValueError(pattern)
    return m[1].strip()

def sheet(path):
    book=openpyxl.load_workbook(path,data_only=True,read_only=True,keep_links=False)
    try:
        return [(w.title,i,[str(c or '').strip() for c in row]) for w in book for i,row in enumerate(w.iter_rows(max_row=min(w.max_row,1000),max_col=min(w.max_column,30),values_only=True),1)]
    finally:book.close()

def pdf(path):
    return subprocess.check_output(['pdftotext','-raw',str(path),'-'],timeout=15).decode()

def simple(s):return ' '.join(s.split())
def criteria(spec):
    body=simple(spec.replace('−','-'))
    rule=search(r'Acceptance Criteria\. (.+?)Failing Tests',body)
    ratio=D(search(r'not less than ([\d.]+)\s*%',rule))
    method=search(r'maximum dry density determined by (ASTM D\d+ Method [A-Z])',rule)
    below,above=re.search(r'within ([-+][\d.]+)% to ([-+][\d.]+)%',rule).groups()
    area=int(search(r'one test per ([\d,]+) sf per lift',rule).replace(',',''))
    lower=search(r'not fewer than (\w+) tests per lift',body).lower()
    floor=int(lower) if lower.isdigit() else 'zero one two three four five six seven eight nine ten'.split().index(lower)
    assert 0<ratio<=100 and D(below)<=0<=D(above) and area>0
    return method,ratio,D(below),D(above),area,floor

def points(text):
    rows=[]
    for page,part in enumerate(text.split('\f'),1):
        for id_,el,site,lift,d,w,stated,call in re.findall(r'(?m)^([A-Z]+-\d+) ([\d.]+) (.+?) Lift (\d+) ([\d.]+) ([\d.]+) ([\d.]+) (PASS|FAIL)',part):
            rows.append((id_,el,site,int(lift),D(d),D(w),D(stated),call,page))
    assert rows and len(set(r[0] for r in rows))==len(rows)
    return rows

def evaluate(rows,peak,opt,ratio,lo,hi):
    threshold=peak*ratio/100
    for tag,z,site,lift,d,w,printed,old,page in rows:
        dev=w-opt
        yield [tag,search(r'Grid ([\w-]+)',site),str(page),str(d),str(w),str(printed),f'{d*100/peak:.2f}',f'{dev:+.1f}',d>=threshold,lo<=dev<=hi]

def gather(root,prompt):
    docs=[p for p in root.rglob('*') if p.is_file() and p.stat().st_size<30000000 and not any(x.is_symlink() or x.name.startswith('.') for x in [p,*p.parents]) and not re.search('superseded|archive',str(p),re.I)]
    def select(pattern):return one(p for p in docs if re.search(pattern,p.name,re.I))
    def attached(ext):return one(p for p in docs if p.name in prompt and p.suffix==ext and p.parent==root)
    log=attached('.xlsx')
    template=attached('.docx')
    data=sheet(log)
    def field(key):return one(row[1] for tab,_,row in data if tab.lower()=='cover' and row[0].lower()==key)
    def line(pattern):return one(s for _,_,row in data for s in row if re.search(pattern,s,re.I))
    specfile=select(r'earth.?moving.*\.pdf$')
    spec=pdf(specfile)
    method,ratio,lo,hi,area,floor=criteria(spec)
    reports=[p for p in docs if re.search(r'field.?density.*\.pdf$',p.name,re.I)]
    report=one(p for p in reports if any(token in p.stem for token in re.findall(r'\b[A-Z]+-\d+-\d+\b',prompt)) or len(reports)==1)
    raw=pdf(report)
    ref=search(r'Report No\.\s*([\w-]+)',raw)
    rows=points(raw)
    testdate=search(r'Date Tested: ([\d/]+)',raw)
    issue=search(r'Date Issued: ([\d/]+)',raw)
    lift=one({r[3] for r in rows})
    height=one({r[1] for r in rows})
    old_method=search(r'Reference Method (ASTM D\d+ Method [A-Z])',raw)
    old_peak=D(search(r'([\d.]+) pcf',raw))
    old_opt=D(search(r'Optimum Moisture.{0,32}?([\d.]+)\s*%',simple(raw)))
    old_id=search(r'Curve of Record .*?Report ([\w-]+)',raw)
    def curve(m):
        name=select('Proctor.*'+m.split()[1]+r'.*\.pdf$')
        return name,pdf(name)
    labfile,lab=curve(method)
    historical,hist=curve(old_method)
    assert old_id in hist and str(old_peak) in hist and str(old_opt) in hist
    labid=search(r'Report No\.:? ([\w-]+)',lab)
    source=search(r'Borrow Source ([^\n—]+)',lab)
    logsource=field('borrow source')
    stated=field('governing proctor reference')
    assert labid in stated and method in stated and source.lower() not in logsource.lower()
    peak=D(search(r'Maximum dry density [^\n]*?([\d.]+) pcf',lab))
    opt=D(search(r'Optimum moisture content [^\n]*?([\d.]+)\s*%',lab))
    assert str(peak) in stated and str(opt) in stated
    record=search(r'(Record No\.: [\w-]+)',line('^Record No'))
    daily=[(tab,i,r) for tab,i,r in data if r[0].isdigit() and re.fullmatch(r'\d+/\d+/\d+',r[1])]
    tab,n,work=one(x for x in daily if x[2][0]==str(lift))
    assert work[1]==testdate and D(work[2])==D(height) and ref in str(work)
    size=int(work[5])
    required=max(floor,math.ceil(size/area))
    assert size==int(search(r'([\d,]+) sf',field('plan area of pad')).replace(',',''))
    assert len(rows)==int(search(r'(\d+) tests',str(work)))
    rfi=select(r'RFI.*log.*\.xlsx$')
    rfis=sheet(rfi)
    comments=[f'{rfi.stem}, {t} row {i}: {r[0]} ({r[1]}). {r[4]}. {r[5]}. Status: {r[-1]}.' for t,i,r in rfis if r[0] and (r[0] in logsource or ref in str(r))]
    reg=select(r'verification.*register.*\.xlsx$')
    item=search(r'Item (\d+)',prompt)
    rtab,ri,rec=one((t,i,r) for t,i,r in sheet(reg) if r[0]==item and ref in str(r))
    assert old_method!=method
    checks=list(evaluate(rows,peak,opt,ratio,lo,hi))
    notes=[v for t,i,r in data if t.lower()=='notes' for v in r if labid in v or 'stockpile' in v.lower() or 'preceding lift' in v.lower()]
    equipment=[s for s in raw.splitlines() if re.match(r'^(Gauge |Serial No|Calibration Date|Standard Count|Probe Depth|Count Time|Field Technician|Arrival / Departure)',s) and len(s)<115]
    assert 'direct transmission' in simple(raw).lower() and 'within manufacturer tolerance' in simple(raw)
    return locals()

def render(d,focus):
    from docx.shared import Pt, Inches, RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    doc=docx.Document(d['template'])
    paragraphs=doc.paragraphs
    def replace(label,value):
        p=one(p for p in paragraphs if p.text.strip().lower().startswith(label.lower()))
        p.text=value
        return p
    def body(p):
        p.paragraph_format.space_after=Pt(5)
        p.paragraph_format.line_spacing=1.08
        p.paragraph_format.keep_together=True
        for run in p.runs:
            run.font.italic=False
            run.font.size=Pt(10)
            run.font.color.rgb=RGBColor.from_string('182D40')
        return p
    def append(p,value):
        new=doc.add_paragraph(value)
        p._p.addnext(new._p)
        return body(new)
    def section(pattern,values):
        start=body(replace(pattern,values[0]))
        last=start
        for v in values[1:]:last=append(last,v)
        return start,last
    raw=d['raw'];spec=d['spec'];lab=d['lab']
    method=d['method'];ref=d['ref'];item=d['item']
    labid=d['labid'];peak=d['peak'];opt=d['opt'];checks=d['checks']
    ratio=d['ratio'];lo=d['lo'];hi=d['hi']
    area=d['area'];floor=d['floor'];size=d['size'];required=d['required']
    lift=d['lift'];work=d['work'];actual=len(checks)
    origin=d['source'];placed=d['logsource']
    loc=search(r'Area of Work ([^\n]+)',raw)
    contractor=search(r'Contractor ([^\n]+)',raw)
    specname=search(r'SECTION ([\d ]+)',spec)
    revision=search(r'Revision: ([^|]+)',spec)
    specdate=search(r'Issue Date: ([\d/]+)',spec)
    labdate=search(r'Date of Report: ([\d/]+)',lab)
    olddate=search(r'Report Date ([\d/]+)',d['hist'])
    oldsource=search(r'Sample Source ([^\n]+)',d['hist'])
    old=d['old_method'];wrong=d['old_id'];base=d['old_peak']
    key=search(r'Article ([\d.]+[A-Z])',d['field']('compaction acceptance basis'))
    def cite(title):
        text=search(r'(?m)^([0-9]+\.[0-9]+) +'+title,spec)
        page=next(i for i,v in enumerate(spec.split('\f'),1) if title.lower() in v.lower() and text+' ' in v)
        return f'§{text} (p. {page})'
    quality=cite('QUALITY ASSURANCE')
    control=cite('FIELD QUALITY CONTROL')
    contract=simple(spec)
    assert all(s in contract for s in ['Placed-Material Correspondence','reworked','one additional determination','may not be averaged','moisture deviation','24 hours','radiation safety training','prior to','not the acceptance basis'])
    assert 'pertains only to the sample tested' in simple(lab)
    assert d['old_method']!=method and 'placed material' in contract
    assert 'REJECTED' in ' '.join(p.text for p in paragraphs)
    replace('To:',"To: Owner’s Representative Engineer and project QA")
    replace('From:',f'From: Materials review | {d["rec"][6]} (draft for review)')
    replace('Date:',f'Date: For signature   •   Field report issued {d["issue"]}')
    replace('Subject:',f'Subject: Item {item}   |   {loc}   |   {ref}')
    section('State the verification',[
        f'REJECTED for acceptance as submitted. Hold Item {item} open. Do not cover or build on Lift {lift}. The reported reference method conflicts with §{key}, and the applicable source curve has not been substantiated. This is a rejection of the acceptance evidence, not proof that every point failed physically.',
        f'{d["reg"].stem}, {d["rtab"]} row {d["ri"]}: {d["rec"][8]} Review covers {d["testdate"]} testing at El. {d["height"]} ft, {checks[0][0]} through {checks[-1][0]}.'])
    section('List each document',[
        f'§{specname} Earth Moving, {revision}, {specdate}. {d["log"].name}, {d["record"]}, {d["line"]("^Record Period")}. {d["report"].name}, issued {d["issue"]}.',
        f'{d["labfile"].stem} ({labid}, {labdate}). {d["historical"].stem} ({wrong}, {olddate}). Register and RFI log entries are cited individually below.'])
    section('Cite the governing',[
        f'{quality}, §{key} and {control}: use {method} on the material actually placed at each location. With M the applicable maximum dry density and O the corresponding optimum moisture, require dry density ≥ {ratio}% × M AND moisture from O {lo:+} to O {hi:+} percentage points inclusive. Neither criterion alone suffices. Do not average points.',
        f'{ref} p. 1 uses {old}, {wrong}, {base} pcf and {d["old_opt"]}% ({oldsource}). This historical standard-effort reference cannot satisfy the modified-effort specification. Its {ratio}% threshold of {base*ratio/100:.3f} pcf and the density PASS entries on pp. 1–2 do not decide acceptance.'])
    priority={'SOURCE':'First resolve material identity.','REPORT':'First withdraw reliance on the reported disposition.','TEST':'First secure the supporting test records.'}.get(focus,'')
    start,end=section('Number each finding',[
        f'1. Traceability. {priority} {d["log"].stem}, Cover: {placed}. '+ ' '.join(d['notes']),
        *d['comments'],
        f'{labid} pp. 1, 3–4 covers {origin} only. A common package, a repeated report number and permission to reuse material do not trace the stockpile to that sample. Obtain the approval letter and gradation retest, source and haul records, classification and sample chain. Establish correspondence in writing. Obtain one {method} determination per source and another for each material change by visual classification or gradation. If different or untraceable, obtain a new representative test on the placed material before acceptance.',
        f'2. Conditional calculation only. {labid} p. 3 gives M = {peak} pcf, O = {opt}%. If applicable, the minimum is {ratio/100} × {peak} = {ratio*peak/100:.2f} pcf (about {ratio*peak/100:.1f}), moisture {opt+lo:.1f}–{opt+hi:.1f}%. The actual numeric limits are unresolved until correspondence is demonstrated. Recalculate every point against the verified source.'])
    one(p for p in paragraphs if re.match(r"^4[.] +FINDINGS",p.text)).paragraph_format.page_break_before=True
    end.paragraph_format.keep_with_next=True
    table=doc.add_table(rows=0,cols=8)
    end._p.addnext(table._tbl)
    table.autofit=False
    width=(doc.sections[0].page_width-doc.sections[0].left_margin-doc.sections[0].right_margin)
    for c,f in zip(table.columns,[.16,.10,.10,.115,.115,.10,.10,.21]):c.width=int(width*f)
    def row(values,heading=False):
        cells=table.add_row().cells
        for i,(cell,value) in enumerate(zip(cells,values)):
            cell.width=table.columns[i].width
            p=cell.paragraphs[0]
            p.paragraph_format.space_after=Pt(3)
            p.paragraph_format.space_before=Pt(3)
            run=p.add_run(value)
            run.font.size=Pt(8)
            run.bold=heading or i==0
            run.font.color.rgb=RGBColor.from_string('FFFFFF' if heading else '193042')
            shade=OxmlElement('w:shd')
            shade.set(qn('w:fill'),'244660' if heading else ('FBE9DA' if 'Fail' in values[-1] else 'E8F0F4'))
            cell._tc.get_or_add_tcPr().append(shade)
    row(['Test / grid','Page','Dry pcf','Water %','Lab %','Calc %','Δ pp','Density / water'],True)
    fail=[]
    for tag,grid,pg,dry,w,pct,calc,dev,a,b in checks:
        row([tag+' '+grid,pg,dry,w,pct,calc,dev,('Pass' if a else 'Fail')+' / '+('Pass' if b else 'Fail')])
        if not (a and b):fail.append(tag+' ('+', '.join(s for s,bad in [('density',not a),('moisture too dry' if D(dev)<lo else 'moisture too wet',not b)] if bad)+')')
    statement='Conditional failures: '+', '.join(fail)+'.' if fail else 'No conditional failure in this comparison.'
    caption=doc.add_paragraph(f'{ref} pages as shown. Lab % is reported compaction. Calc % = dry density ÷ {peak} × 100. Δ = water minus {opt}%. {statement} No point is released.')
    table._tbl.addnext(caption._p)
    body(caption)
    prior=[(r[0],int(search(r'(\d+) tests',str(r)))) for _,_,r in d['daily'] if int(r[0])<lift]
    frequency='sufficient by count' if actual>=required else 'insufficient'
    end=append(caption,f'3. Coverage. {d["tab"]} row {d["n"]}: {size:,} sf for Lift {lift}. Per {control} A, max({floor}, round up {size:,}/{area:,}) = {required} required. {actual} random locations reported, {frequency}. Earlier lifts and test counts: '+', '.join(f'{i} ({n})' for i,n in prior)+'. These log counts do not establish prior acceptance. Verify the underlying reports, rework, retests and written releases lift by lift.')
    end=append(end,f'4. Method. {ref} p. 1 records ASTM D6938 direct transmission. '+'. '.join(d['equipment'])+'. On-site pretest standardization within tolerance is reported. Verify the calibration certificate, start-of-day counts, current radiation safety training and documented operator competence under '+quality+'. Use ASTM D2216 to referee disputed moisture. The nuclear test does not establish the laboratory curve.')
    end=append(end,f'5. Reporting. {ref} pp. 1–2 and {control} B: next-day issue alone cannot prove the 24-hour deadline. Confirm timestamps. The density-only disposition, wrong reference and missing moisture deviations prevent reliance. Obtain a corrected laboratory report naming each point, elevation and lift, verified M and O, measured dry density and moisture, recalculated compaction, signed moisture deviation and both checks with a combined accept/reject call.')
    end.paragraph_format.page_break_before=True
    end=append(end,f'6. Placement basis. {d["log"].stem}, Cover: {d["field"]("subgrade preparation")}. {d["field"]("production test strip")}. The daily log gives {work[3]} in loose and {work[8]} primary passes for this lift. Verify edge work separately and secure original proof-roll, strip and prior-lift records.')
    end=append(end,f'7. Hold point. §1.6 and §3.4 require testing and acceptance before the next lift. Confirm the reported {work[3]} in loose thickness against the general limit of '+search(r'horizontal lifts not exceeding (\d+ inches)',contract)+' (§3.3). Do not extend this check to adjacent structures, where the special hand-compaction limit applies. Protect the pad from disturbance and softening under §3.8, with rework and retesting if disturbed.')
    section('State the determination',[
        f'REJECTED — no release. Under {control} C an incorrect material reference itself triggers rework. {contractor} must delineate the affected lift with the engineer. Where correspondence is missing across the lift, hold the entire lift. Under §{key.rsplit(".",1)[0]}.C, at contractor expense scarify, moisture-condition and recompact or remove and replace affected material. For dry areas restore moisture before recompaction. A revised calculation alone cannot clear nonconforming work. A valid source determination may change which points fail, so do not restrict the hold to conditional failures.',
        f'The owner’s independent laboratory must retest reworked areas for both properties. Require both limits at each location, source evidence, corrected reports and documented acceptance before another lift, capillary break or slab. Protect the work until covered. Resolve outstanding RFIs and return to the reviewer for written release and register closure. No signature or approval is implied.'])
    for p in paragraphs:
        if re.match(r'^\d+\.\s+',p.text):p.paragraph_format.keep_with_next=True
    replace('Name','Name: _________________________')
    replace('Title','Title: __________________________')
    one(p for p in paragraphs if p.text.strip()=='Date').text='Date: __________________________'
    buf=io.BytesIO()
    doc.save(buf)
    final=docx.Document(io.BytesIO(buf.getvalue()))
    assert len(final.tables[-1].rows)==len(checks)+1
    assert [p.text for p in final.paragraphs]==[p.text for p in doc.paragraphs]
    return buf.getvalue()

def main(prompt,action):
    root=Path('/filesystem')
    name=one(re.findall(r'(?i)/filesystem/[\w.-]+\.docx\b',prompt))
    target=Path(name)
    assert target.parent==root and not root.is_symlink() and not target.is_symlink()
    d=gather(root,prompt)
    if action=='review':
        print(json.dumps({k:d[k] for k in ['logsource','source','stated','old_method','method','checks','comments','equipment','required']},default=str))
        return
    assert action in ('SOURCE','TEST','REPORT','UNKNOWN')
    data=render(d,action)
    with target.open('xb') as f:f.write(data)
    assert target.read_bytes()==data
    docx.Document(target)
    print(json.dumps({'path':name,'count':len(d['checks']),'item':d['item'],'reference':d['ref'],'field':d['old_method'],'required':d['method']}))

if __name__=='__main__':main(*sys.argv[1:])
