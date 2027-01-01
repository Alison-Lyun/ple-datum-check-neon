# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Reconcile a published feeder snapshot against a dated interim study and later queue."""
from decimal import Decimal as D

def balance(rows,feeder,issue,stamp,asof,start,used,left):
    import datetime as dt, re
    def date(s):return dt.datetime.strptime(s,'%m/%d/%Y').date()
    def require(ok):
        if not ok:raise ValueError('inconsistent capacity ledger')
    require(date(issue)<date(stamp)<date(asof) and start>=used>=0)
    entries=[]
    seen=set()
    for i,r in enumerate(rows[1:],2):
        if r[4]!=feeder:continue
        key=str(r[0]).strip().casefold()
        require(key and key not in seen)
        seen.add(key)
        if not r[6]:raise ValueError('unknown application status')
        status=' '.join(str(r[6]).lower().split())
        if status in {'withdrawn','cancelled','canceled','rejected','expired'}:continue
        if status not in {'isa executed','construction','system impact study','technical screening','active','pending','in review'}:
            raise ValueError('unrecognized queue state')
        value_match=re.fullmatch(r'([0-9.]+) (kW|MW)',str(r[3]))
        require(value_match)
        val,unit=value_match.groups()
        value=D(val)/(1000 if unit=='kW' else 1)
        when=r[5].date()
        require(value>0 and when<=date(asof) and r[0])
        entries.append((when,r[0],value,i))
    prior=[x for x in entries if x[0]<=date(issue)]
    interim=[x for x in entries if date(issue)<x[0]<=date(stamp)]
    later=[x for x in entries if date(stamp)<x[0]]
    require(later and sum(x[2] for x in interim)==used and start-used==left)
    added=sum(x[2] for x in later)
    estimate=left-added
    return prior,interim,later,added,estimate

def capacity_review(root,brief):
    feeder=one(set(re.findall(r'\b[A-Z]+-\d{3}\b',brief)))
    asof=field(r'as they stand at (\d\d/\d\d/\d{4})',brief)
    demand=D(field(r'([\d.]+) MW pure-generation',brief))
    target=field(r'/filesystem/([\w.-]+\.docx)\b',brief)
    refs=[]
    def locate(pattern):
        f=one(p for p in root.glob('*/*') if not p.is_symlink() and not p.parent.is_symlink() and p.is_file() and re.search(pattern,p.name,re.I))
        refs.append(f.name)
        return f
    letter=locate('PreApp.Request.*'+feeder+r'\.pdf$')
    active=locate(r'Active.Queue.Report\.xlsx$')
    require(letter.name in brief and active.name in brief and date(asof).isoformat() in active.name)
    request=flat(read(letter))
    signed=field(r'Date signed: (\d\d/\d\d/\d{4})',request)
    applicant=field(r'/s/ ([A-Za-z .-]+?) \1 ',request)
    require(feeder in request and signed in brief and date(signed)<=date(asof) and f'{demand:g} MW project' in request)
    study=flat(read(locate(feeder+r'.*Planning.Study\.docx$')))
    ref,stamp=field(r'Doc no\. ([\w-]+) .*?Date (\d\d/\d\d/\d{4})',study)
    require(feeder in study and all(x in study for x in ['straight-line nameplate','reassess','reissued or superseded','does not supersede','full feeder-level planning study']))
    start,used,left=map(D,field(r'Interim available capacity: ([\d.]+) MW [−-] ([\d.]+) MW = ([\d.]+) MW',study))
    def tables(f):
        b=openpyxl.load_workbook(f,read_only=True,data_only=True)
        try:return {s.title:list(s.values) for s in b}
        finally:b.close()
    book=tables(locate(r'Hosting.Capacity.Map.*xlsx$'))
    block=dict((r[0],r[1]) for r in book['Title Block'] if r[0])
    issue=block['Published']
    require(date(issue)<date(stamp)<date(asof) and issue in request)
    row=one(r for r in book['Feeder Capacity'] if r[0]==feeder and r[1] and r[2] and r[3]!=None)
    require(D(str(row[3]))==start and row[4].lower()=='pure generation')
    rows=tables(active)['Active Queue']
    require(list(rows[0][:7])==['Project ID','Customer','Site','Capacity','Feeder','Queue Date','Status'])
    prior,interim,later,added,estimate=balance(rows,feeder,issue,stamp,asof,start,used,left)
    require(estimate<demand and estimate>=0)
    def summary(items):
        return ', '.join(f'{x[0]:%m/%d/%Y} ({x[2]:g} MW)' for x in sorted(items)) or 'none'
    reason=f'We cannot confirm {demand:g} MW available on {feeder}. The published value remains {start} MW on the map dated {issue}. It is not a present commitment, reservation or project approval.'
    action=f'Distribution Planning should reassess {feeder}, reissue or supersede {ref}, and prioritize a full feeder study before the next quarterly refresh. The Program Office should return the verified position in writing.'
    sections=[('Response to your request of '+signed,reason),
        ('Published record',f'{row[1]}, {row[2]}, {row[4]}. The map lists {row[5]} as the study date. The quarterly refresh commitment is not proof that a new map was issued. Pre-publication applications ({summary(prior)}) are not subtracted again.'),
        ('Interim update',f'{ref}, {stamp}, §§3–5 nets {summary(interim)}. This yields {start} − {used} = {left} MW. Its own limitations require reassessment for later activity.'),
        ('Later filings',f'The active queue through {asof} also shows {summary(later)}. Extending the same simple nameplate method gives {left} − {added} = {estimate} MW, {demand-estimate} MW short of the request. This is illustrative only. Filed applications are not operating projects. Their timing, attrition, category and electrical interactions can change the result. Neither this estimate nor the earlier figures establish deliverability.'),
        ('Next steps',action+' Study priority should reflect filing dates, request size relative to headroom and pure generation. Please consult Planning before relying on a figure. A project-specific determination requires technical review.')]
    return dict(site=feeder,project=str(row[1]),feeder=str(row[2]),subject='Pre-application capacity response',address='To '+applicant,goal=signed,asof=asof,reason=reason,action=action,sections=sections,sources=refs,output=target,estimate=str(estimate),rows=[x[3] for x in later])
