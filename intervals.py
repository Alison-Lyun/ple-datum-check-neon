# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Review interval-load records against a supplied solar screening procedure."""
import datetime as dt, json, re, sys
from pathlib import Path
import openpyxl, pymupdf
from docx import Document
from docx.shared import Pt, Inches

def require(condition):
    if not condition:raise ValueError('Incomplete or incompatible record')
def only(seq):
    v,=seq
    return v
def compact(s):return ' '.join(s.split())
def read_pdf(file):
    with pymupdf.open(file) as doc:return compact(' '.join(p.get_text() for p in doc))
def intervals(file,feeder,start,end,lo,hi,cadence):
    book=openpyxl.load_workbook(file,read_only=True,data_only=True)
    try:
        sheet=only(book.worksheets)
        rows=iter(sheet.values)
        headers=[]
        for _ in range(10):
            row=next(rows)
            headers.append(' '.join(str(x) for x in row if x))
            if row[:2]==('Timestamp','Feeder Load (kW)'):break
        else:raise ValueError('Unknown columns')
        meta=' '.join(headers)
        require('Feeder: '+feeder+' ' in meta and f'Interval: {cadence} min' in meta and sheet.max_column==2)
        step=dt.timedelta(minutes=cadence)
        allrows=[]
        for stamp,val in rows:
            require(isinstance(stamp,dt.datetime))
            if start<=stamp<end:
                require(stamp==start+len(allrows)*step and type(val) in (int,float) and val>=0)
                allrows.append((val,stamp))
        require(start+len(allrows)*step==end)
        day=[pair for pair in allrows if lo<=pair[1].time()<hi]
        alt=[pair for pair in allrows if lo<=pair[1].time()<=hi]
        require(len(day)==(end-start).days*((hi.hour-lo.hour)*60+hi.minute-lo.minute)//cadence)
        return len(allrows),min(allrows),len(day),min(day),len(alt),min(alt)
    finally:book.close()

def evaluate(root,instruction):
    files=[p for p in root.rglob('*') if p.is_file() and not p.is_symlink() and not any(a.startswith('.') for a in p.relative_to(root).parts)]
    def select(pattern):return only(p for p in files if re.search(pattern,p.name,re.I))
    prior=only(p for p in files if p.suffix=='.docx' and p.name in instruction)
    data=only(p for p in files if p.suffix=='.xlsx' and p.name in instruction)
    target=only(n for n in re.findall(r'[\w.-]+\.docx\b',instruction) if n!=prior.name)
    asof=dt.datetime.strptime(only(re.findall(r'\b\d\d/\d\d/\d{4}\b',instruction)),'%m/%d/%Y')
    doc=Document(prior)
    fields={r.cells[0].text:r.cells[1].text for t in doc.tables for r in t.rows if len(r.cells)==2}
    require('solar' in fields['Resource type'].lower())
    feeder=fields['Subject feeder']
    require(feeder in instruction and feeder in fields['Point of interconnection'])
    value,unit=fields['Requested capacity'].split()
    kw=float(value)*{'MW':1000,'kW':1}[unit]
    head=next(t for t in doc.tables if t.cell(0,0).text=='Doc no.')
    ref,version,issued=[c.text for c in head.rows[1].cells[:3]]
    proc=select('Supplemental.Review.Procedure.*pdf$')
    text=read_pdf(proc)
    code=re.search(r'([A-Z]+-\d+ Rev \d+).*?Effective (\d\d/\d\d/\d{4})',text)
    require(dt.datetime.strptime(code[2],'%m/%d/%Y')<=asof)
    require(all(k in text for k in ('Requested DER capacity must be ≤','most recent complete twelve','fifteen-minute intervals','start time','advance','supersede','inconclusive','Screen E')))
    bounds=re.search(r'within (\d\d:\d\d)\s*[–-]\s*(\d\d:\d\d) local clock',text)
    lo,hi=[dt.time.fromisoformat(x) for x in bounds.groups()]
    limit=re.search(r'exceed ([\d.]+)% of its interrupting rating',text)[1]
    end=asof.replace(day=1)
    start=end.replace(year=end.year-1)
    prior_kw,prior_unit=fields['Feeder minimum load identified'].split()
    prior_kw=float(prior_kw)*{'MW':1000,'kW':1}[prior_unit]
    require(not any(re.search('outage|switching|load.transfer',f.stem,re.I) for f in files))
    total,(night,ns),n,(low,ts),m,(incl,its)=intervals(data,feeder,start,end,lo,hi,15)
    require(prior_kw!=low and 'Sixty' in fields['Interval cadence'] and not lo<=ns.time()<hi)
    names=[]
    for pattern in ('Existing.DER.Register.*xlsx$', 'Active.Queue.*xlsx$', 'On.Hold.Queue.*xlsx$'):
        f=select(pattern)
        book=openpyxl.load_workbook(f,read_only=True,data_only=True)
        try:
            for sheet in book:
                for row in sheet.values:
                    require(not any(feeder in str(v) or fields['Applicant'] in str(v) for v in row))
        finally:book.close()
        names.append(f.name)
    require(not any(feeder.lower() in p.name.lower() for p in files if p!=data))
    # Any separate record for this feeder requires another evidence review.
    supporting=[]
    for f in files:
        if f in (prior,data):continue
        ext=f.suffix.lower()
        if ext=='.pdf':content=read_pdf(f)
        elif ext=='.docx':
            d=Document(f)
            content=' '.join(p.text for p in d.paragraphs)+' '+' '.join(c.text for t in d.tables for r in t.rows for c in r.cells)
        elif ext in ('.txt','.eml'):content=f.read_text(errors='replace')
        elif ext=='.xlsx':
            book=openpyxl.load_workbook(f,read_only=True,data_only=True)
            try:
                require(all((sheet.max_row or 0)<50000 for sheet in book))
                content=' '.join(str(v) for sheet in book for row in sheet.values for v in row if v is not None)
            finally:book.close()
        else:continue
        if any(v.casefold() in content.casefold() for v in [feeder,fields['Project'],fields['Applicant']]):
            require('hosting_capacity_map' in f.stem.lower())
            supporting.append(f.name)
    require('shall be advanced to a study agreement' in text and 'inconclusive on the record' in text)
    require('study agreement' in text and 'five (5) business days' in text)
    passed=kw<=low
    details=[('A','Aggregate penetration','No matching feeder entry found in '+', '.join(names)+'. Missing rows do not establish zero existing or queued capacity. Confirm totals and the applicable limit.'),
             ('B','Voltage and flicker','Obtain a current feeder planning study or a voltage-rise calculation using verified conductor and transformer impedances.'),
             ('C','Fault duty and coordination',f'Obtain device ratings, fault contributions and protection margins to test the {limit}% ceiling and coordination requirements.'),
             ('D','Solar minimum load',f'{kw:g} kW '+('≤' if passed else '>')+f' {low:g} kW. Margin {low-kw:+g} kW.'),
             ('E','Reverse power','Confirm the aggregate against transformer reverse-flow capability and verify reverse-power settings.')]
    summary=dict(feeder=feeder,requested_kw=kw,minimum_kw=low,minimum_time=str(ts),count=n,records=total,screen='PASS' if passed else 'FAIL',procedure=code[1],unresolved='A, B, C, E',prior=ref,output=target)
    summary['source']=data.name
    summary['support']=supporting
    summary['endpoint_kw']=incl
    summary['absolute_kw']=night
    summary['decision']=re.search(r'application shall be advanced to a ([a-z ]+) rather than',text)[1]
    def write(focus):
        out=Document()
        out.core_properties.author='Datum Check'
        section=out.sections[0]
        section.top_margin=section.bottom_margin=Inches(.6)
        section.left_margin=section.right_margin=Inches(.75)
        out.styles['Normal'].font.size=Pt(10)
        out.styles['Normal'].paragraph_format.space_after=Pt(5)
        out.add_heading('Supplemental review  /  '+fields['Project'],0)
        out.add_paragraph(f"{fields['Applicant']}  |  {feeder}  |  {kw:g} kW solar  |  Record date {asof:%m/%d/%Y}")
        out.add_paragraph(f"Application ID unverified. Prior memo {ref} is a document identifier only. Confirm the filed application, single-line diagram, inverter certification and control narrative.")
        out.add_heading('Disposition  /  Advance to '+summary['decision'],1)
        out.add_paragraph(f"{code[1]} §§2–3. Screen D {summary['screen']}. The other four screens remain inconclusive on the reviewed evidence. Section 2 routes inconclusive cases to study. Do not issue clearance or rely on the prior minimum-load comparison.")
        table=out.add_table(rows=0,cols=2);table.style='Table Grid'
        table.columns[0].width=Inches(1.55);table.columns[1].width=Inches(5.45)
        for key,label,desc in details:
            cells=table.add_row().cells
            cells[0].text=key+'  /  '+(summary['screen'] if key=='D' else 'Inconclusive')
            cells[1].text=label+'. '+desc
        if supporting:out.add_paragraph('Planning context only: '+', '.join(supporting)+'. A hosting map cannot certify queue completeness, protection settings, a current voltage study or reverse-flow capability.')
        out.add_heading('Screen D  /  Recalculation under §§4–5',1)
        out.add_paragraph(f'{data.name}. Last twelve complete months, {start:%m/%d/%Y} through {end-dt.timedelta(days=1):%m/%d/%Y}. All {total:,} feeder intervals were consecutive and unique. Use local 15-minute starts from {lo:%H:%M} inclusive to {hi:%H:%M} exclusive. Evaluated {n:,} starts. The minimum was {low:,} kW ({low/1000:g} MW) at {ts:%m/%d/%Y %H:%M}. Including the endpoint gives {m:,} starts and {incl:g} kW at {its:%m/%d/%Y %H:%M}.')
        out.add_paragraph(f'Excluded {total-n:,} out-of-window starts, including the absolute minimum {night:,} kW at {ns:%m/%d/%Y %H:%M}. No outage, transfer or switching markers in the two-column export. Zero additional exclusions. Confirm the event log before release. Neither a planning minimum nor hosting capacity substitutes for AMI.')
        out.add_heading('Supersession  /  §6',1)
        out.add_paragraph(f"Supersede {ref} {version} dated {issued} ({prior.name}), including its {fields['Feeder minimum load identified']} basis and reported {fields['Interval cadence']} cadence. Preserve the countersigned original. Flag and cross-reference its cover to {target} when issued. File within five business days of completion. The unresolved screens independently require study.")
        out.add_paragraph('Review priority — '+dict(BOTH='Confirm interval exclusions with operations and request missing network evidence from planning.',DATA='Confirm interval exclusions with operations.',NETWORK='Request missing network evidence from planning.')[focus])
        out.add_paragraph('Engineering simulation only. Authorized review and signature pending.  Reviewer __________  Date __________')
        path=root/target
        require(not path.exists() and not path.is_symlink())
        from io import BytesIO
        buf=BytesIO();out.save(buf)
        verified=Document(buf)
        require(len(verified.tables[0].rows)==5 and ref in ' '.join(p.text for p in verified.paragraphs))
        with path.open('xb') as f:f.write(buf.getvalue())
        require(Document(path).tables[0].cell(3,0).text.endswith(summary['screen']))
    return summary,write
if __name__=='__main__':
    info,save=evaluate(Path('/filesystem'),sys.argv[1])
    if sys.argv[2]!='READ':save(sys.argv[2])
    print(json.dumps(info))
