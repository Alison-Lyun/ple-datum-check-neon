# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Join dated permit evidence, agreements and auxiliary power paths for simulated reviews."""
import datetime as dt, re, json, sys, io
from pathlib import Path
from docx import Document
from docx.shared import Pt, Inches
import openpyxl,pymupdf

def require(ok):
    if not ok:raise ValueError('Commissioning evidence is incomplete or ambiguous')
def one(xs):
    x,=xs
    return x
def field(pattern,text):
    return one(re.findall(pattern,text,re.I))
def flat(s):return ' '.join(s.split())
def date(s):return dt.datetime.strptime(s,'%m/%d/%Y').date()
def read(p):
    if p.suffix.lower()=='.pdf':
        with pymupdf.open(p) as d:return '\n'.join(x.get_text() for x in d)
    if p.suffix.lower()=='.docx':
        d=Document(p)
        return '\n'.join(x.text for x in d.paragraphs)
    if p.suffix.lower()=='.xlsx':
        b=openpyxl.load_workbook(p,read_only=True,data_only=True)
        try:return '\n'.join('|'.join(str(c or '') for c in row).rstrip('|') for s in b for row in s.values)
        finally:b.close()
    raise ValueError()
def skid_review(schedule,permit_text,request,equipment,cutoff):
    """Raise a documentation question for exposed routes on the AC side only.
    Reference scope: NFPA 70 (2023) 338.12(B)(2), 690.31(C)(1)(a).
    Never infer all field markings from a schedule.
    """
    if not re.search(r'National Electrical Code, 2023 edition',permit_text):return
    if 'ac collection system' not in request.lower() or 'ac collection system' not in equipment.lower():return
    number,revision,issue=field(r'Drawing ([\w-]+) Rev (\w+), (\d\d/\d\d/\d{4})',schedule)
    require(date(issue)<=date(cutoff))
    rows=[line.split('|') for line in schedule.splitlines()]
    skids=[r for r in rows if len(r)==6 and re.fullmatch('SK-[0-9]+',r[0])]
    require(skids and len({r[0] for r in skids})==len(skids))
    counts={}
    for row in skids:
        for entry in row[1].split(','):
            n,model=one(re.findall(r'^\s*(\d+) x ([\w-]+)\s*$',entry))
            counts[model]=counts.get(model,0)+int(n)
    circuits=[r for r in rows if len(r)==7 and r[0].endswith('to its ACP breaker')]
    require(len(circuits)==len(counts) and set(r[1] for r in circuits)==set(counts))
    flags=[]
    for run,model,amps,breaker,wire,ground,raceway in circuits:
        if 'on the skid frame' not in raceway.lower() or 'conduit' not in raceway.lower():continue
        if not re.fullmatch(r'3 x 1/C .+ Type USE-2',wire.strip(),re.I):continue
        if re.search(r'\b(?:RHW|XHHW|THWN|THHW|THW|RHH)\b',wire,re.I):continue
        flags.append(f'{counts[model]} × {model} ({wire})')
    if not flags:return
    return (f'{number} Rev {revision} ({issue}) lists '+', '.join(flags)+
        f' across {len(skids)} skids. These inverter-to-combiner AC runs are in conduit on the skid frame. '
        'The schedule shows only USE-2. The permit adopts the 2023 NEC. Confirm §338.12(B)(2) with the authority having jurisdiction. '
        'The route shown does not emerge from the ground to terminate outdoors. Steel conduit alone does not change the cable listing. '
        'The PV array DC provision in §690.31(C)(1)(a) does not establish suitability for these AC leads. '
        'Disabled generation does not demonstrate isolation from the utility side. This is an unresolved record check, not a finding about unseen jacket markings.')

def review(root,brief):
    site=one(set(re.findall(r'\b[A-Z]+-\d{4}-\d{4}\b',brief)))
    output=field(r'/filesystem/([\w.-]+\.docx)\b',brief)
    stamp=field(r'as (?:it|they) stand[s]? at (\d{2}/\d{2}/\d{4})',brief)
    files=[p for p in root.rglob('*') if p.is_file() and not any(a.is_symlink() for a in (p,*[q for q in p.parents if q!=root and q.is_relative_to(root)])) and 'superseded' not in str(p).lower()]
    refs=[]
    def load(pattern,match=''):
        choices=[]
        for f in files:
            if re.search(pattern,f.name,re.I) and f.stat().st_size<10**7:
                content=read(f)
                if match in flat(content):choices.append((f.name,content))
        name,text=one(choices);refs.append(name)
        return text
    checklist=load('^'+re.escape(site)+'.*Commissioning.Checklist.*pdf$')
    info=flat(checklist)
    require(stamp in info and site in info)
    project=field(r'Site name (.+?) Application ',info)
    customer=field(r'Customer (.+?) Site address ',info)
    require(project in brief)
    contractor,permit=field(r'Contractor (.+?) \(permit ([\w-]+)\)',info)
    feeder=field(r'Feeder ([\w-]+) Contractor',info)
    contract=flat(load('Executed.Summary.*pdf$',site))
    permit_text=flat(load('Electrical.Permit.*pdf$',permit))
    require(project in permit_text and customer in permit_text and feeder in contract and customer in contract)
    request=flat(load('Request.*pdf$',site))
    goal=field(r'Requested by .{1,120}? for (\d\d/\d\d/\d{4})\b',info)
    require(goal in request and goal in brief and date(stamp)<date(goal))
    equipment=load('^'+re.escape(site)+'.*Equipment.Schedule.*xlsx$')
    require(site in equipment)
    paragraphs=[]
    def note(head,body):paragraphs.append((head,body))
    if 'pre-pto backfeed' in brief.lower():
        require(all(x in contract.lower() for x in ['pre-pto backfeed','stays disabled','does not operate in parallel','switching order']))
        require('No permitted work shall be energized before final approval' in permit_text)
        require(not any('final' in f.name.lower() and permit in f.name for f in files))
        booked=field(r'Booked for (\d\d/\d\d/\d{4})',info)
        require(booked in request and date(booked)>date(stamp))
        person=field(r'([A-Z][a-z]+ [A-Z][a-z]+), Project Manager',request)
        require(person in brief)
        subject='Pre-PTO backfeed'
        address=f'To {person}, {customer}'
        reason=f'Permit {permit} requires final approval before energization. An inspection booked for {booked} is not approval.'
        note('Decision',f'We cannot confirm energization on {goal} on the present record. {reason} This restriction covers the transformer and AC collection system even with generation disabled.')
        note('Scope of the agreement',f'The executed agreement allows construction and commissioning power on written request. Your letter satisfies the request step. It does not displace the permit. Generation must remain disabled with no parallel operation. This review grants no permission to operate. PTO-stage witness and live telemetry conditions are separate.')
        skid=load('^'+re.escape(site)+'.*Inverter.Skid.Schedule.*xlsx$')
        require(site in skid)
        concern=skid_review(skid,permit_text,request,equipment,stamp)
        if concern:note('AC wiring evidence',concern)
        days=(date(goal)-date(booked)).days
        action=f'{customer} must obtain final approval through permit holder {contractor}, clear any corrections or reinspections and provide dated written evidence covering the requested scope to Commissioning before backfeed.'
        if concern:
            action+=f' {contractor} should document the installed markings and listing for the actual aboveground AC use, or correct the installation. {customer} should submit revised records and the authority’s written acceptance before any release.'
        note('Before the requested date',action+f' The booking leaves {days} calendar days to the target. Neither inspection outcome nor correction time is assured. Commissioning must verify the approval and refer any discrepancies to the authority. If incomplete, defer and request a new date. Distribution Operations controls switching under its own order.')
    else:
        require('Permission to Operate' in brief and 'witness test required' in info.lower())
        subject='Permission to operate'
        address='To '+field(r'Draft a memo to ([^ ]+)',brief)+', System Operations Center  /  For P.E. review'
        agreement=flat(load('Executed.Agreement.*docx$',project))
        standard=flat(load('Telemetry.*Standard.*pdf$'))
        witness=flat(load('^'+re.escape(site)+'.*Witness.Test.Record.*pdf$'))
        approval=flat(load('Final.Approval.*pdf$',permit))
        monitoring=flat(load('^'+re.escape(site)+'.*Monitoring.*xlsx$'))
        require(all(x in agreement for x in ['6.1 Witness test','POI recloser is kept open','6.2 Permission to operate','telemetry is live','7.2 Telemetry','B.2 Interconnection','not part of the Company']))
        require(all(x in standard for x in ['at the moment Permission to Operate','SOC Shift Supervisor','minimum four (4) hour','not stale','§6.2']))
        require('Final Approved' in approval and 'witness engineer: /s/' in witness.lower() and 'disposition: pass' in witness.lower())
        accepted=field(r'Final approval (\d\d/\d\d/\d{4})',info)
        when=field(r'Held (\d\d/\d\d/\d{4}) under switching order',info)
        require(accepted in approval and when in witness and date(when)<=date(stamp) and date(accepted)<=date(stamp))
        capacity=int(field(r'Nameplate (\d+) kW ac',info))
        threshold=int(field(r'≥\s*(\d+) kW requires utility-owned',standard))
        require(capacity>=threshold)
        board=field(r'PV switchboard ([\w-]+) with',agreement)
        transformer=field(r'step-up transformer ([\w-]+),',agreement)
        aux,panel=field(r'(?m)^([\w-]+)\|Auxiliary transformer:[^\n]+?breaker in '+re.escape(board)+r'[^\n]+?to the ([\w-]+) main breaker',equipment)
        circuit,hours=field(r'(?m)^'+re.escape(panel)+r'\|Auxiliary panel:[^\n]+?Circuit (\d+): dedicated [^\n]+?utility RTU[^\n]+?UPS[^\n]+?\(([\d.]+) h at the RTU load',equipment)
        require(not re.search(r'(?i)independent|alternate source|standby generator|alternate supply',equipment+' '+agreement))
        require('to '+board in equipment and 'DAS-1' in monitoring and 'DAS-1' in agreement)
        span=(date(goal)-date(when)).days
        require(float(hours)>=4 and float(hours)<24*(span-1))
        reason=f'ISA §§6.1–6.2 require the POI recloser open before permission except during the witness test, yet require live telemetry at issuance. The documented RTU supply depends on the isolated side.'
        note('Decision',f'Hold. Do not issue PTO on {goal} on this record. {reason} The proposed date remains unconfirmed.')
        note('Power path',f'ISA Exhibit B.2 and the equipment schedule trace the source from the POI through {transformer}, {board}, {aux}, {panel} circuit {circuit}, then the UPS to the RTU. The {hours} h UPS meets the four-hour minimum but cannot bridge the {span} calendar days from the {when} witness test. No sustained independent source is established. Exhibit B.3 separates customer DAS-1 monitoring from utility telemetry.')
        note('What has cleared',f'Permit {permit} received final approval on {accepted}. The checklist requires a witness test. The signed record dated {when} reports a pass. Neither proves present telemetry. Do not reopen the separately assigned reviews.')
        action=f'Under ISA §7.2, {customer} must arrange and document an approved independent station supply with the contractor, preserving the dedicated backed circuit. Obtain required design and inspection approvals and demonstrate sustained service with the POI open.'
        note('Before issue',action+' Commissioning must verify evidence with SCADA/EMS and record acceptance. No schedule for this change is established. Do not close the recloser to manufacture eligibility.')
        note('At issue',f'The {capacity} kW facility meets the {threshold} kW threshold. Under TCS-02 §§5–6 the on-shift SOC Shift Supervisor must verify approved communication, refresh cadence and all required valid points at issuance, including block and aggregate data. Record confirmation in the interconnection file. Stale, forced or bad data do not qualify. This final check cannot be completed in advance.')
    return dict(site=site,project=project,feeder=feeder,subject=subject,address=address,goal=goal,asof=stamp,reason=reason,action=action,sections=paragraphs,sources=refs,output=output)

def render(root,d,lead):
    dest=root/d['output']
    require(dest.parent==root and not dest.is_symlink() and not dest.exists())
    doc=Document()
    doc.core_properties.author='Datum Check'
    sec=doc.sections[0]
    sec.top_margin=sec.bottom_margin=Inches(.62)
    sec.left_margin=sec.right_margin=Inches(.78)
    doc.styles['Normal'].font.size=Pt(10.5)
    doc.styles['Normal'].paragraph_format.space_after=Pt(5)
    doc.add_heading(d['subject']+'  /  '+d['project'],0)
    doc.add_paragraph(d['address'])
    doc.add_paragraph(f"Record through {d['asof']}     |     {d['site']}     |     {d['feeder']}")
    for head,body in d['sections']:
        doc.add_heading(head,2)
        doc.add_paragraph(body)
    doc.add_heading('Record index',2)
    p=doc.add_paragraph()
    for i,name in enumerate(d['sources']):
        p.add_run(('   •   ' if i else '')+name).font.size=Pt(8)
    if lead=='LETTER':doc.add_paragraph('Sincerely,\nDER Program Office  /  Commissioning')
    doc.add_paragraph('Simulation draft for authorized review. No permission or switching authority granted.\nReviewing engineer __________________________      Date _______________')
    out=io.BytesIO();doc.save(out)
    def validate(data):
        text=' '.join(x.text for x in Document(io.BytesIO(data)).paragraphs)
        require(all(v in text for v in [d['reason'],d['goal'],d['site'],d['action'],*d['sources']]))
    validate(out.getvalue())
    with dest.open('xb') as fp:fp.write(out.getvalue())
    validate(dest.read_bytes())

if __name__=='__main__':
    base=Path('/filesystem')
    data=review(base,sys.argv[1])
    if sys.argv[2]!='READ':
        require(sys.argv[2] in ('LETTER','MEMO'))
        render(base,data,sys.argv[2])
    print(json.dumps(data))
