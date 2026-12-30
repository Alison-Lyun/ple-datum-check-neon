# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Cross-check drainage schedules against plan sheets and unit-cost items."""
from decimal import Decimal as Money, ROUND_CEILING
from collections import defaultdict
import re,subprocess
from pathlib import Path

def require(test):
    if not test:raise ValueError('incomplete or conflicting records')

def number(v):
    return Money(str(v).replace(',','').replace('$',''))

def cash(v):
    return f'${v:,.2f}'

def ceil_units(v,unit=1):
    return (v/unit).to_integral_value(rounding=ROUND_CEILING)*unit

def match_one(items):
    chosen,=items
    return chosen

def raw_plan(path):
    return subprocess.run(['pdftotext','-raw',str(path.resolve()),'-'],capture_output=True,check=True,timeout=12).stdout.decode('utf8','replace')

def ledger(book,section):
    sheet=match_one(s for s in book if s.title.lower()=='estimate')
    lines={};totals=[];reported=None;construction=None;allowance=None;posted=None
    for i,row in enumerate(sheet.values,1):
        key,desc,q,u,rate,ext=row[:6]
        label=str(desc).lower()
        if re.fullmatch(section+r'\.\d+',str(key)):
            require(str(key) not in lines and number(q)*number(rate)==number(ext))
            lines[str(key)]=(str(desc),number(q),u,number(rate))
        if label.startswith('section '+section+' subtotal'):reported=number(ext)
        if label.startswith('construction subtotal ('):construction=number(ext)
        if label.startswith('allowances ('):allowance=number(ext)
        if 'rounded up' in label and 'estimate' in label:posted=number(ext)
        if isinstance(key,int) and isinstance(ext,(int,float)):totals.append(number(ext))
    require(lines and sum(q*p for _,q,_,p in lines.values())==reported and sum(totals)==construction)
    return lines,reported,construction,allowance,posted

def pipe_data(book):
    pipe=match_one(s for s in book if 'pipe schedule' in s.title.lower())
    spans=defaultdict(list);nodes={};last=None
    for r in pipe.values:
        if not re.fullmatch(r'R\d+',str(r[0])):continue
        require((not last or r[1]==last) and number(r[3])>0)
        spans[int(r[4])].append((r[0],number(r[3])))
        last=r[2]
    losses=match_one(s for s in book if 'junction' in s.title.lower())
    for row in losses.values:
        k=str(row[0]).split()[0]
        if re.fullmatch(r'[A-Z]+-\d+',k):nodes[k]=str(row[1]).lower()
    require(len(nodes)==sum(map(len,spans.values()))+1)
    return spans,nodes

def structures(text,nodes):
    depths={};inlets=[]
    fmt=r'\b([A-Z]+-\d+) (.{1,75}?) (\d+\+\d+\.\d+) ([\d,]+\.\d+) (?:[\d,]+\.\d+|—) ([\d,]+\.\d+) \d+″ RCP'
    for tag,desc,station,rim,inv in re.findall(fmt,text):
        require(tag in nodes)
        for term in ('manhole','curb inlet'):
            require((term in desc.lower())==(term in nodes[tag]))
        if 'manhole' in desc.lower():depths[tag]=number(rim)-number(inv)
        if 'curb inlet' in desc.lower():inlets.append(tag)
    require(set(depths)=={k for k,v in nodes.items() if 'manhole' in v})
    require(set(inlets)=={k for k,v in nodes.items() if 'curb inlet' in v})
    return depths,inlets

def reconcile(query,book,hgl,plans,rates,sources):
    section=match_one(set(re.findall(r'(?i)\bsection (\d+)\b',query)))
    who=re.search(r'(?i)memo to ([\w .-]+?) for my signature',query)[1]
    date=re.search(r'(?i)dated (\d+/\d+/\d{4})',query)[1]
    parts=re.split(r'(?m)^[\f ]*SHEET ([A-Z]-\d+) [—-]',plans)
    wanted=set(re.findall(r'\b[A-Z]-\d+\b',query))
    sheets={n:' '.join(v.split()) for n,v in zip(parts[1::2],parts[2::2]) if n in wanted}
    require(set(sheets)==wanted)
    def sheet(term):return match_one((k,v) for k,v in sheets.items() if term.lower() in v.lower())
    profile,detail=sheet('Structure Schedule')
    basin,drain=sheet('downstream apron')
    site,grading=sheet('top of berm elevation:')
    lines,previous,construction,allowances,posted=ledger(book,section)
    band=number(re.search(r'rounded up to the next (\$[\d,]+)',rates,re.I)[1])
    require(ceil_units(construction+allowances,band)==posted)
    tariff={}
    for code,desc,unit,rate in re.findall(r'(?m)^('+section+r'\.\d+) (.+?) (LF|SY|CY|EA|LS|VF) (Actual[^\n]*|\$[\d,.]+)',rates):
        tariff[code]=(desc,unit,None if 'Actual' in rate else number(rate))
    def find(data,pattern):return match_one(k for k,r in data.items() if re.search(pattern,r[0],re.I))
    def price(pattern):
        k=find(tariff,pattern)
        return k,tariff[k][-1]
    spans,nodes=pipe_data(hgl)
    depths,inlets=structures(detail,nodes)
    rows=[];revised=Money(0);used=set()
    def line(old,new,q,rate,source,reason):
        nonlocal revised
        if old:
            require(old not in used)
            used.add(old)
            _,qty,u,cost=lines[old]
            original=qty*cost
            start=f'{qty} {u} @ {cash(cost)}'
        else:start='Omitted';original=0
        unit=tariff[new][1] if new in tariff else lines[old][2]
        amount=q*rate
        label=(old+' → '+new if old and new!=old else new)
        rows.append('|'.join([label,start,f'{q} {unit} @ {cash(rate)}',cash(amount),cash(amount-original),source+' · '+reason]))
        revised+=amount
    for size,records in sorted(spans.items()):
        pattern=rf'^{size}-inch RCP'
        code,rate=price(pattern)
        raw=sum(length for tag,length in records)
        require(str(size)+'″ RCP' in detail)
        line(find(lines,pattern),code,ceil_units(raw),rate,profile,f'{size} in RCP, {records[0][0]}–{records[-1][0]}, {raw} LF')
    diameter=int(re.search(r'manholes are (\d+)-foot',detail,re.I)[1])*12
    code,rate=price(rf'manhole, {diameter}-inch')
    threshold=number(re.search(r'depth ≤ ([\d.]+)',tariff[code][0])[1])
    line(find(lines,'storm drain manhole,'),code,len(depths),rate,profile,f'{diameter} in manholes, count combined structures once')
    extra={k:d-threshold for k,d in depths.items() if d>threshold}
    if extra:
        code,rate=price('manhole additional depth')
        line(None,code,sum(extra.values()),rate,profile,f'Rim to outlet invert above {threshold} ft')
    size,up,down=re.search(r'(\d+)″ RCP from outlet structure.{1,140}?outlet elev\. ([\d,.]+)′, invert at existing stub ([\d,.]+)′',drain).groups()
    slope=number(re.search(size+r'″ RCP downstream of headwall.{1,100}?sloped at ([\d.]+)%',drain)[1])
    run=(number(up)-number(down))*100/slope
    code,rate=price('^'+size+'-inch RCP')
    require(code not in lines and run>0 and size+'″ RCP' in grading)
    line(None,code,ceil_units(run),rate,site+'/'+basin,f'{size} in outlet RCP, new run only')
    kind,opening=re.search(r'Curb inlets are Type (\w+) with (\d+)-foot',detail).groups()
    require(not any('Type '+kind in d for d,_,_ in tariff.values()))
    width,length,rock=re.search(r'Downstream apron: (\d+)′ × (\d+)′ grouted rip-rap, D50 = (\d+)″',drain).groups()
    require(not any('grouted riprap' in d.lower() and 'D50 = '+rock+' ' in d for d,_,_ in tariff.values()))
    ramp=match_one(k for k,(desc,u,rate) in tariff.items() if 'access ramp' in desc.lower() and ' AC ' in desc)
    top=number(re.search(r'Top of berm elevation: ([\d,.]+)′',grading)[1])
    bottom=number(re.search(r'Basin bottom elevation: ([\d,.]+)′',grading)[1])
    ramp_w,grade=re.search(r'Ramp width (\d+)′. longitudinal grade ([\d.]+)%',drain).groups()
    surface=re.search(r'Surface: ([^•]+?)\.',drain)[1]
    gate=re.search(r'Vehicle gate at top of ramp: (\d+)′ wide swing gate',drain)[1]
    require('aggregate base' in surface and ' AC ' not in surface and 'maintenance path' in drain)
    require(not any(re.search(r'(?i)\b(?:gate|maintenance path)\b',desc) for desc,_,_ in tariff.values()))
    run_ramp=(top-bottom)*100/number(grade)
    require(run_ramp>0)
    for k,(desc,q,u,unit) in lines.items():
        if k in used:continue
        ref=site+'/'+basin
        reason=desc.split(',')[0]+' held, no new measured basis'
        price_now=unit
        if k not in tariff:reason='Unlisted allowance retained, no substitute'
        elif tariff[k][2] is None:reason='Outlet structure, Actual held'
        elif 'catch basin' in desc.lower():reason=f'Type {kind} unmatched, allowance held';ref=profile
        elif 'riprap' in desc.lower():reason=f'Grouted {rock} in unmatched, amount held'
        else:
            require(tariff[k][1]==u)
            price_now=tariff[k][-1]
            if 'headwall' in desc.lower():reason='Headwalls held, no separate added headwall';ref=profile+'/'+basin
            if 'junction' in desc.lower() or 'drop inlet' in desc.lower():ref=profile
        line(k,k,q,price_now,ref,reason)
    require(used==set(lines))
    total=construction-previous+revised+allowances
    bond=ceil_units(total,band)
    project=str(book['Estimate']['A1'].value).split('—')[0].strip()
    block=[f'# {project} · Drainage estimate review · Section {section}',f'To {who}   |   {date}   |   Draft for signature',
           f'Hold release to the surety broker. Corrected Section {section} subtotal {cash(revised)} ({cash(round(revised))} to the dollar). Revised rounded bond {cash(bond)}. The change to the section is {cash(revised-previous)} from {cash(previous)}.',
           '## Item reconciliation · USD',
           '|Pay item|Prior basis|Revised basis|Extension|Change|Sheet and finding']
    block+=['|'+s for s in rows]
    block += [f'Outside scope unchanged. Construction {cash(construction)} less {cash(previous)} plus {cash(revised)} = {cash(total-allowances)}. Add agreed lump sums {cash(allowances)} once. Round {cash(total)} up to the next {cash(band)} per the published schedule. Original rounded bond {cash(posted)}.',
              '## Source checks and exceptions',
              f'{profile} · Structure Schedule and hydraulic junction losses agree on {len(depths)} manholes. The nominal {diameter//12} ft inside diameter controls. Measure rim to outgoing invert, applying the {threshold} ft base to each structure separately. Do not round vertical feet like pipe runs.',
              'Depth / excess in ft: '+', '.join(f'{tag} {d}/{extra.get(tag,0)}' for tag,d in depths.items())+'.',
              f'{profile} · Count {len(inlets)} Type {kind} curb inlets with {opening} ft openings at '+', '.join(inlets)+'. No matching type in the published section. Retain the original catch basin extension pending a specific price, without applying a different inlet depth rate.',
              f'{profile} · Sum hydraulic pipe reaches by pay diameter before rounding upward. The last reach to basin inflow is already included. It is separate from the outlet to the existing stub.',
              f'{site} and {basin} · New {size} in RCP length = ({up} − {down}) ft / {slope}% = {run} LF. Exclude the existing stub. Keep the outlet structure at its carried actual amount.',
              f'{basin} · Downstream apron {width} × {length} ft = {int(width)*int(length)} sf or {int(width)*int(length)/9:.2f} sy. No match for grouted D50 {rock} in. Neither loose rock on fabric nor a different grouted size is equivalent. Retain the carried amount, without pricing a duplicate apron.',
              f'{site} and {basin} · The {ramp_w} ft ramp at {grade}% has a projected run of {run_ramp:.2f} ft and area of {run_ramp*number(ramp_w)/9:.2f} SY. Surface: {surface}. Item {ramp} requires pavement. No exact match for this base-only ramp, the maintenance path or the {gate} ft swing gate. No amount previously carried for these omissions. Obtain project pricing before release. Do not substitute a rate from outside this section. Storage volume does not establish excavation. No new measured fence run is established.',
              '## Review before signature',
              'Sources: '+', '.join(sources)+'.',
              'Prepared for review only. Signature ________________________']
    return '\n'.join(block)

def cost_review(files,request):
    if not re.search(r'(?i)\bbond\b',request) or not re.search(r'(?i)\bsubtotal\b',request):return
    import openpyxl
    def select(ext,needle):
        return match_one(p for p in files if p.suffix.lower()==ext and re.search(needle,p.stem,re.I))
    est=select('.xlsx','estimate')
    hydraulic=select('.xlsx','hgl|hydraulic')
    plan=select('.pdf','improvement[ _-]plans')
    price=select('.pdf','unit[ _-]cost')
    a,b=[openpyxl.load_workbook(p,read_only=True,data_only=True,keep_links=False) for p in (est,hydraulic)]
    try:
        return reconcile(request,a,b,raw_plan(plan),raw_plan(price),[p.name for p in (est,hydraulic,plan,price)])
    finally:a.close();b.close()
