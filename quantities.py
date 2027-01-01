# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Assemble schedule-driven material estimates, net price bands and gross packaging."""
from decimal import Decimal as D
from collections import defaultdict
import math,json

def rate(row,n):
    breaks=[(int(re.match(r'\d+',b)[0]),D(p)) for b,p in zip(row[4::2],row[5::2])]
    return max(pair for pair in breaks if pair[0]<=n)[1]

def bill(parts,prices,spare):
    required=Counter()
    for counts in parts.values():required.update(counts)
    rows=[];total=D(0)
    for item,n in sorted(required.items()):
        r=prices[item];carton=int(r[3]);cost=rate(r,n)
        assert n>0 and carton>0 and cost>0
        for (mark,condition),items in sorted(parts.items()):
            q=items[item]
            if q:
                rows.append([item,r[1],mark,condition,q,r[2],cost,q*cost])
                total+=q*cost
        buy=math.ceil(n*(1+spare)/carton)*carton
        assert buy>=n*(1+spare) and buy%carton==0
        rows.append([item,r[1],'(PURCHASE)','(STOCK)',buy,r[2],cost,buy*cost])
    assert total==sum(n*rate(prices[k],n) for k,n in required.items())
    return rows,total

def components(desc,condition,prices):
    counts=Counter()
    def add(pattern,n=1):
        options=[k for k,r in prices.items() if re.search(pattern,r[1],re.I)]
        if not options:raise ValueError('No catalogue match for '+pattern)
        counts[min(options,key=lambda k:rate(prices[k],n))]+=n
    rated='RATED' in condition
    masonry='MASONRY' in condition
    if 'DUCT' in desc and 'DETECTOR' in desc:
        add('installation.*duct')
        return counts
    if 'PULL' in desc and 'BOX' in desc:
        add('box.*pull')
        if rated:add('pad.*firestop')
        return counts
    if 'FLOOR' in desc and 'BOX' in desc:
        add('box.*floor')
        return counts
    if 'DETECTOR' in desc:add('photoelectric.*'+('access' if 'FLOOR' in desc else 'ceiling'))
    elif 'RECEPTACLE' in desc:
        if 'ISOLATED' in desc:
            add('receptacle.*isolated')
            add('insulated.*grounding')
        elif 'WEATHER' in desc or 'GROUND-FAULT' in desc or condition=='DAMP':add('receptacle.*GFCI.*weather')
        else:add('receptacle.*duplex.*spec',2 if 'QUADRAPLEX' in desc else 1)
    elif 'STATION' in desc:add('station.*manual')
    elif 'NOTIFICATION' in desc:add(r'notification, (?:horn|buzzer)-strobe' if 'AUDIBLE' in desc else 'notification, strobe')
    elif 'JUNCTION' in desc:add('cover.*blank')
    else:raise ValueError('unresolved type')
    add('box.*masonry' if masonry else 'box.*outlet.*square')
    if not masonry and condition!='DAMP' and not any(w in desc for w in ['JUNCTION','DETECTOR','NOTIFICATION','STATION']):add('ring.*plaster')
    if rated:add('pad.*firestop|firestop.*pad')
    return counts

def assignment(row):
    desc=row[1].upper()
    if 'EMERGENCY' in row:return 'EMERGENCY'
    if 'ISOLATED GROUND' in desc:return 'IG'
    if 'CEILING' in row or 'DUCT' in desc:return 'CEILING'
    if 'ACCESS FLOOR' in ' '.join(row):return 'ACCESS-FLOOR'
    return None

def wall_lines(path):
    # Estimate long partition runs by projecting coloured hatches, avoiding sheet furniture.
    with Image.open(path) as im:
        w,h=im.size
        a=np.array(im.crop((0,0,int(.68*w),int(.86*h))).convert('RGB'),dtype=np.int16)
    r,g,b=a.transpose(2,0,1)
    red=(r>b+12)&(g<b+10)&(r<240)
    sand=(r>b+8)&(g>b+4)&(r<240)&~red
    lines=[]
    for mask,kind in [(red,'RATED-2HR'),(sand,'DRY-MASONRY')]:
        for axis in [0,1]:
            for i,j in spans(mask.mean(axis)>.023):
                if j-i<4:continue
                along=(mask if axis==0 else mask.T)[:,i:j].any(1)
                z=np.flatnonzero(along)
                if len(z)>65:lines.append((axis,(i+j)/2,int(z.min()),int(z.max()),kind))
    return lines

def cloud(path):
    a=raster(path)
    a=a[:,:int(a.shape[1]*.68)]
    crossings=(a[1:]&~a[:-1])
    profile=crossings.sum(0)
    runs=[]
    for l,r in spans(profile>max(25,len(a)*.013)):
        if not 6<=r-l<=.005*len(a):continue
        xx=l+int(np.argmax(profile[l:r]))
        points=np.flatnonzero(crossings[:,xx])
        close=points[:-1][np.diff(points)<len(a)*.006]
        if len(close)>.8*len(points):
            runs.append((xx,*np.percentile(close,[2,98]),len(close)))
    for x,y0,y1,n in runs:
        for u,v0,v1,m in runs:
            if u-x>100 and abs(n-m)<n*.15 and abs(v0-y0)+abs(y1-v1)<(y1-y0)*.2:
                return (x,y0,u,y1)

def identify(documents,pattern):
    return next((p,v) for p,v in documents.items() if re.search(pattern,v,re.I))

def revisions(docs,marks,observations):
    notes=[]
    for p,v in docs.items():
        if not re.search('addendum',p.name,re.I):continue
        txt=' '.join(v.upper().replace('*','').split())
        if 'CLOUDED' not in txt or 'DELETE' not in txt:continue
        old=re.search(r'DELETE (?:THE )?(\w+) RECEPTACLE',txt)
        new=re.search(r'ADD.{0,165}?ONE (\w+) RECEPTACLE EACH',txt)
        order=re.search('FIRST(?:,? (?:AND )?SECOND)?(?:,? (?:AND )?THIRD)? DELETED',txt)
        if not (old and new and order):continue
        count=1+int('SECOND' in order[0])+int('THIRD' in order[0])
        def lookup(word):
            choices=[k for k,r in marks.items() if 'RECEPTACLE' in r[1] and word in r[1]]
            return min(choices,key=lambda k:len(marks[k][1]))
        before,after=lookup(old[1]),lookup(new[1])
        regions=[]
        for sheet,obs in observations.items():
            if not any(k==before for k,*_ in obs):continue
            area=cloud(sheet)
            if not area:continue
            x,y,u,v=area
            group=[item for item in obs if item[0]==before and x<item[1]<u and y<item[2]<v]
            if len(group)>=count:regions.append((sheet,group))
        if len(regions)!=1:
            notes.append(p.name+' revision cloud ambiguous. Reconcile before purchase.')
            continue
        sheet,group=regions[0]
        for row in group:observations[sheet].remove(row)
        for row in sorted(group,key=lambda item:item[2],reverse='SOUTH' in txt)[:count]:
            observations[sheet].append((after,*row[1:]))
        notes.append(f'{p.name} governs the cloud on {sheet.stem}. Removed {len(group)} {before}, added {count} {after} in stated order.')
    return notes

def capture(root):
    marks,docs,shapes,sheets=scan(root)
    if not sheets or len(marks)<2:raise ValueError('no plan series')
    observations={p:detect(p,shapes) for p in sheets}
    added=0
    for p,obs in observations.items():
        n=len(obs)
        overlaps(p,shapes,obs)
        added+=len(obs)-n
    arch=next(root.rglob('*partition*plan*.png'),None)
    readers=bay_readers(arch,observations) if arch else {}
    notes=[note for p,obs in observations.items() for note in audit_icons(p,shapes,marks,obs)]
    for i,note in enumerate(notes):
        point=re.search(r'pixel [(]([0-9]+),([0-9]+)[)]',note)
        for p in observations:
            if point and p.stem in note and p in readers:notes[i]+=' Grid bay '+readers[p](*map(int,point.groups()))+'.'
    notes+=revisions(docs,marks,observations)
    notes.append(f'C1/C2: {added} additional symbol matches before revisions using interior ink and counterspaces where outlines contact other marks.')
    loc=Counter();sources=defaultdict(set);uncertain=[]
    wet=close_note_gaps(aprons(arch)) if arch else []
    base_lines=wall_lines(arch) if arch else []
    perimeter=[v for v in base_lines if v[0]==1]
    if len(perimeter)==2:
        t,b=sorted(r[1] for r in perimeter)
        for u in [min(r[2] for r in perimeter),max(r[3] for r in perimeter)]:base_lines.append((0,u,t,b,'DRY-STUD'))
    notes.append('C5/C8: weather resistance specifies the device, not the wall. An undrawn outlet serving mechanical equipment has no named partition, so the brief defaults it to DRY-STUD. Retain weather-resistant GFCI and extra-duty cover requirements. Drawn outlets follow the stippled area.')
    notes.append('C8: nearest partition centreline on the registered partition plan after branch, scheduled mount and damp stipple checks. Detail projections use 1:20 against 1:75. Review devices at apron boundaries.')
    for p,obs in observations.items():
        sheet=p.stem.split('_')[0]
        lines=wall_lines(p)
        for k,x,y,error in obs:
            row=marks[k]
            project=getattr(readers.get(p),'to_plan',None)
            pt=project(x,y) if project else None
            xx,yy=pt or (x,y)
            candidates=base_lines if pt else lines
            damp=pt and any(l<=xx<=r and t<=yy<=b for l,t,r,b in wet)
            def distance(line):
                axis,t,lo,hi,_=line
                a,b=(xx,yy) if axis==0 else (yy,xx)
                return math.hypot(t-a,max(0,b-hi,lo-b))
            cond=assignment(row) or ('DAMP' if damp else min(candidates,key=distance)[-1] if candidates else 'DRY-STUD')
            sources[k].add(sheet)
            if error>.105:uncertain.append(f'{sheet} {k} ({x},{y})')
            bay=readers[p](x,y) if p in readers else 'UNRESOLVED'
            loc[sheet,k,bay,cond]+=1
    for p,k,n,c,bays in implied(root,marks,observations,readers):
        sheet=p.stem.split('_')[0]
        sources[k].add(sheet)
        assert len(bays)==n
        for bay in bays:loc[sheet,k,bay,c]+=1
        notes.append(f'C5: {sheet}, {k} +{n} ({c}) from sheet notes and partition plan. Check allocation at match lines. Bay totals assume perimeter-to-first and last-to-perimeter spans.')
    if not loc:raise ValueError('no measurements')
    notes+=['Low confidence matches for review: '+', '.join(uncertain)] if uncertain else []
    return loc,marks,docs,sources,notes
