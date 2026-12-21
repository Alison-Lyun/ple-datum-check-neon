# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Derive results only from explicit limits, consistent units and complete series."""
import math,re,csv,io

def crossing(rows,j,value):
    if len(rows)<2 or any(not all(map(math.isfinite,r)) for r in rows):return
    if any(x[0]>=y[0] for x,y in zip(rows,rows[1:])):return
    if rows[0][j]>=value:return
    for x,y in zip(rows,rows[1:]):
        if x[j]<value<=y[j]:
            frac=(value-x[j])/(y[j]-x[j])
            return [a+(b-a)*frac for a,b in zip(x,y)]

def bands(reference,observed,percent):
    width=abs(reference)*percent/100
    delta=observed-reference
    return dict(error=round(delta,4),tolerance=round(width,4),upper=round(reference+width,4),within=abs(delta)<=width)
def series(text):
    rows=csv.reader(io.StringIO(text))
    head=next((r for r in rows if r and not r[0].strip().startswith('#')),[])
    if not head or not re.fullmatch(r'(time|elapsed)[ _]+(min|s|sec|h|hr)',head[0].strip(),re.I):return
    data=[[float(v) for v in r] for r in rows if r and not r[0].startswith('#')]
    if not data or any(len(r)!=len(head) for r in data):return
    return head,data

def analyze(documents):
    output=[]
    limits={}
    policies=[]
    budgets=[]
    for name,text in documents.items():
        if not name.lower().endswith(('.pdf','.txt','.md','.docx')):continue
        norm=' '.join(text.split())
        for line in text.splitlines():
            if not re.search(r'\brise\b|\bincrease\b',line,re.I):continue
            match=re.search(r'(\d+(?:\.\d+)?)\s*(?:deg|°)\s*([CF])\b',line,re.I)
            if not match:continue
            if not re.search(r'limit|criterion|threshold|shall not exceed|must not exceed|must be below',line,re.I):continue
            kind='mean' if re.search(r'mean|avg|average',line,re.I) else 'max' if re.search(r'single|peak|maximum',line,re.I) else None
            if not kind:continue
            key=kind,float(match[1]),match[2].upper()
            tail=norm.partition(' '.join(line.split()))[2][:170]
            ref=re.search(r'(?:reached at|reached first at|^\s*)\s*(\d+(?:\.\d+)?)\s*(min|s|sec|h|hr)\b',line[match.end():]+' '+tail,re.I)
            if key not in limits or ref:limits[key]=(name,(float(ref[1]),ref[2]) if ref else None)
        if re.search(r'root[- ]sum[- ]square|\bRSS\b',norm,re.I):
            u=re.findall(r'(?i)(?:default value[^±.]{0,60}|component[ \w]+?=\s*)±\s*(\d+(?:\.\d+)?)\s*(min|s|sec|h|hr)\b',norm)
            if 2<=len(u)<=8 and len(set(k for _,k in u))==1:
                budgets.append((name,math.hypot(*(float(n) for n,_ in u)),u[0][1]))
                output.append(f'{name}: independent-component RSS of {u} = {math.hypot(*(float(n) for n,_ in u)):.3f} {u[0][1]} if all stated terms apply. Check for overrides.')
        policy=re.search(r'(?:absolute error|\|E\|)\s*(?:≤|<=)\s*(\d+(?:\.\d+)?)\s*%\s*of\s*(?:D\b|measured|observed|reference)',norm,re.I)
        if policy:policies.append((name,float(policy[1])))
    for filename,text in documents.items():
        if not filename.endswith('.csv'):continue
        try:parsed=series(text)
        except (ValueError,csv.Error):continue
        if not parsed:continue
        head,data=parsed
        unit=re.split('[ _]+',head[0])[-1]
        results=[]
        audit=[]
        for j,col in enumerate(head[1:],1):
            for (kind,rise,scale),(name,observed) in limits.items():
                if not col.lower().endswith('_'+scale.lower()):continue
                pattern='mean|avg|average' if kind=='mean' else 'peak|max|maximum'
                if not re.search(r'\b('+pattern+r')\b',col.replace('_',' '),re.I):continue
                limit=data[0][j]+rise
                sample=crossing(data,j,limit)
                if not sample:continue
                t=sample[0]
                desc=f'{filename}, {col}: initial {data[0][j]:g} + rise {rise:g} = {limit:g} deg{scale} ({name}). Linear first crossing {t:.4f} {unit}.'
                if observed and observed[1]==unit:
                    desc+=f' Reference {observed[0]:g} {unit}.'
                    for pname,pct in policies:
                        b=bands(observed[0],t,pct)
                        label='inside' if b['within'] else 'outside'
                        desc+=f" Under {pname}, signed error {t:g} − {observed[0]:g} = {b['error']:+g} {unit}. This is {label} the {pct:g}% allowance of ±{b['tolerance']:g} {unit}. Highest in-band prediction {b['upper']:g} {unit}."
                        audit.append((t,col,observed[0],unit,label))
                for k,other in enumerate(head[1:],1):
                    if k!=j and other.endswith('_'+scale) and re.search('_(mean|average|avg)_',other,re.I):
                        desc+=f' Difference vs {other} there: {sample[j]-sample[k]:.3f} deg{scale}.'
                output.append(desc)
                results.append((t,observed))
        if len(results)==2:
            times=sorted(t for t,_ in results)
            gap=f'First-to-second interval {times[1]-times[0]:.3f} {unit}.'
            if all(r and r[1]==unit for _,r in results):gap+=f' Reference interval {abs(results[0][1][0]-results[1][1][0]):.3f} {unit}.'
            output.append(gap)
            if len(audit)==2 and any(re.search(r'earli(?:er|est).{0,60}govern',s,re.I|re.S) for s in documents.values()):
                time,key,datum,units,state=min(audit)
                delta=time-datum
                if len(budgets)==1 and budgets[0][2]==units:
                    source,unc,_=budgets[0]
                    output.append(f'Conditional on the unmodified independent terms in {source}, E = S − D = {delta:+.3f} {units}. Combined validation uncertainty u_val = {unc:.3f} {units}.')
                    output.append(f'E ± u_val = {delta:+.3f} {units} ± {unc:.3f} {units}')
                    output.append(f'Absolute error {abs(delta):.3f} {units} is {"greater than" if abs(delta)>unc else "no greater than"} the combined uncertainty. Interval from {delta-unc:+.3f} {units} to {delta+unc:+.3f} {units}. Recheck component substitutions before relying on this interval. Uncertainty does not expand a fixed acceptance band.')
                if len(policies)==1:
                    source,percent=policies[0]
                    bounds=bands(datum,time,percent)
                    margin=abs(delta)-bounds['tolerance']
                    direction='later' if delta>0 else 'earlier' if delta<0 else 'at the same time as observed'
                    output.append(f'The predicted crossing occurs {direction}. Absolute error minus allowed error = {margin:+.3f} {units}. Largest continuous prediction satisfying the limit is {bounds["upper"]:g} {units}, or {math.floor(bounds["upper"])} {units} on a whole-unit grid.')
                output.append(f'Governing first event = {key}. Interpolated prediction {time:.0f} {units} to nearest whole unit vs measured {datum:g} {units}, {state} the permitted error band. Shorter observed duration controls when the first event governs.')
    return output[:20]
