# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Plan full displacement batches, contractor shifts and shared hire by day."""
import random
def treatments(root,lab,circuits):
    quote='vendor_data/*Chemicals*.xlsx'
    products={r[0]:r for r in rows(root,quote)}
    notes=dict(rows(root,quote,'Notes'))
    spent=next(v for v in notes.values() if 'conductivity' in v)
    columns=[]
    for r in circuits:
        key,vs=r['key'],r['vs']
        cleaner=next(k for k,v in products.items() if v[2]=='cleaner' and ('neutral' in v[1])==r['neutral'])
        data=spent.split(cleaner)[1].split(';')[0]
        c0=lookup(r'([\d,]+) microS',data)
        r['spent']=lookup(r'pH (?:of )?([\d.]+\d)',data)
        r['screen']={}
        for metal in sorted(r['pipe_metals']):
            paragraph=spent.split('total '+metal,1)[1].split(';',1)[0]
            value=lookup(r'([0-9.]+) mg/L for '+re.escape(cleaner),paragraph)
            r['screen'][metal]=(value,lab['metals'][metal])
        r['passes']=math.ceil(math.log((c0-lab['cond'])/(lab['cond']*.10))/r['eta'])
        r['endpoint']=lab['cond']+(c0-lab['cond'])*math.exp(-r['eta']*r['passes'])
        def dose(stage,product,target,add,program,lo,hi,days,doc,clause):
            v=products[product]
            qty=vs*8.34*add/1e6/(v[4]/100)/(v[5] or 1) if target else vs*float(v[12].split()[0])/1000
            columns.append([key,stage,program,product,v[3] or '',target,vs,qty,v[8],math.ceil(qty/v[7]),lo,hi,days,doc,clause])
        dose('CHEM_CLEAN',cleaner,'',0,'',None,None,0,'VD-06','Quotation Rev B')
        dispersant=next(k for k,v in products.items() if v[2]=='dispersant')
        dose('CHEM_CLEAN',dispersant,5,5,'',None,None,0,'UFC 3-230-13','5-3.7')
        # Prefer the near-neutral silica package when available to avoid regulated molybdenum losses.
        silicate=next(k for k,v in products.items() if v[3]=='SiO2')
        azole=next(k for k,v in products.items() if v[2]=='azole')
        for stage,level,added,hi,days,clause in [('PASSIVATE',40,40,8.5,14,'Table 5-15'),('FINAL_FILL',80,40,8.5,0,'6-2.2.5')]:
            # Apply the narrower of both film bands (Section 3.8, UFC Tables 5-14 and 5-15).
            if days and r['copper']:hi=min(hi,7.9)
            dose(stage,silicate,level,added,'Polysilicate-Azole',7.5,hi,days,'UFC 3-230-13',clause)
            if r['copper']:dose(stage,azole,10,10 if days else 0,'Polysilicate-Azole',7.5,hi,days,'UFC 3-230-13','Table 5-14' if days else '6-2.2.5')
    return columns,products

def periods(a,b,unit):
    for day in range(math.floor(a/unit),math.ceil((b-1e-8)/unit)):
        yield day,(min((day+1)*unit,b)-max(a,day*unit))/(b-a)

def cascade(order):
    # Eligibility follows the actual serial order. Reserve a large donor for a
    # large receiver first. No time overlap and no reuse of any batch.
    available=set(range(len(order)))
    links={}
    for j in sorted(available,key=lambda i:-order[i]['vf']):
        receiver=order[j]
        possible=[i for i in available if i<j and order[i]['vf']>=receiver['vf'] and order[i]['passes']>1]
        if possible:
            i=min(possible,key=lambda i:(order[i]['vf'],-i))
            available.remove(i)
            links[receiver['key']]=order[i]['key']
    return links

def allocate(order,fleet,lab,begin,links):
    water=Counter()
    softened=Counter()
    shifts=set()
    hire=set()
    events=[]
    def limit(day):return lab['limits'].get(day,lab['meter'])
    def book(r,stage,t,h,volume,split=False):
        skids=r['skids'] if stage not in ('HYDRO','HOLD') else ()
        if skids:t=max(t,max(fleet[s]['arrival'] for s in skids))
        count=r['passes'] if split else 1
        while count:
            draw=0 if split and count==r['passes'] and r['key'] in links else volume
            for _ in range(60):
                end=t+h
                shares=list(periods(t,end,24))
                if stage=='FINAL_FILL' and any(softened[d]+draw*f>lab['soft'] for d,f in shares):
                    t=24*(math.floor(t/24)+1)
                    continue
                if all(water[d]+draw*f<=limit(d)+lab['truck']+1e-6 for d,f in shares):break
                t=24*(math.floor(t/24)+1)
            else:raise ValueError('single activity exceeds supply')
            for day,fraction in shares:
                if stage=='FINAL_FILL':softened[day]+=draw*fraction
                water[day]+=draw*fraction
                for s in skids:hire.add((day,s))
            if stage!='HOLD':
                for shift,_ in periods(t,end,12):shifts.add(shift)
            events.append((r['key'],stage,t,end,'+'.join(skids),draw))
            t=end
            count-=1
        return t
    t=0
    for r in order:
        if not r['tested']:t=book(r,'HYDRO',t,r['test_h'],r['vf'])
    t=max(t,begin)
    ready=[]
    for r in order:
        vol=r['vf']
        hour=vol/(60*r['flow'])
        t=book(r,'INITIAL_FLUSH',t,hour,vol)
        t=book(r,'CHEM_CLEAN',t,max(24,hour),vol)
        t=book(r,'DRAIN_RINSE',t,hour,vol,True)
        t=book(r,'PASSIVATE',t,hour+.5,0)
        ready.append((book(r,'HOLD',t,14*24,0),r))
    # Group the restored fills into the fewest practicable regeneration
    # periods, sharing a crew shift. All holds must finish before this batch.
    t=24*math.ceil(max(a for a,r in ready)/24)
    bins=[]
    for start,r in sorted(ready,key=lambda pair:pair[1]['vf']-pair[1]['vs']):
        draw=r['vs']-r['vf']
        available=[b for b in bins if b[0]+draw<=lab['soft']]
        if available:
            batch=max(available,key=lambda b:b[0])
        else:
            batch=[0,[]]
            bins.append(batch)
        batch[0]+=draw
        batch[1].append((start,r))
    ready=[pair for used,group in bins for pair in group]
    for start,r in ready:
        draw=r['vs']-r['vf']
        t=book(r,'FINAL_FILL',max(t,start),draw/(60*r['turn'][0])+.5,draw)
    costs=dict(crew_usd=len(shifts)*lab['shift'],skids_usd=sum(fleet[s]['rental'] for day,s in sorted(hire)),water_usd=sum((min(limit(d),v)*lab['prices'][0]+max(0,v-limit(d))*lab['prices'][1])/1000 for d,v in water.items()))
    return costs,events,water

def plan_jobs(root,circuits,lab,fleet,chem,products,mode):
    milestones={a:24*d for a,b,d,*_ in rows(root,'commissioning/*Milestone*.xlsx')}
    def score(order,start):
        links=cascade(order)
        costs,events,water=allocate(order,fleet,lab,start,links)
        limits={'HYDRO':'TM-1','CHEM_CLEAN':'TM-2','HOLD':'TM-3','FINAL_FILL':'TM-4'}
        late=max([0]+[b-milestones[limits[k]] for _,k,a,b,*_ in events if k in limits])
        # Lower bound for disposal assuming freely divisible batches.
        total=sum(water.values())-sum(r['vs'] for r in order)
        sanitary=min(total,lab['cap']*.99)
        disposal=(sanitary*lab['rate']+(total-sanitary)*lab['haul'])/1000
        return (late,sum(costs.values())+disposal,events[-1][3]),costs,events,water,links
    baseline=score(circuits,0)
    rng=random.Random(0)
    best=baseline
    for _ in range(800):
        candidate=score(rng.sample(circuits,len(circuits)),rng.choice([0,12,24,36,48,60,72,96,168]))
        if candidate[0]<best[0]:best=candidate
    (late,estimate,finish),costs,events,water,links=best
    var=sum(costs.values())
    if late>0:raise ValueError('milestone overrun')
    discharge={}
    for r in circuits:
        for stage,c in [('HYDRO',int(not r['tested'])),('INITIAL_FLUSH',1),('CHEM_CLEAN',1),('DRAIN_RINSE',r['passes']-1)]:
            if c:discharge[r['key'],stage]=r['vf']*c
    for r in circuits:
        if r['key'] in links:
            discharge[links[r['key']],'DRAIN_RINSE']-=r['vf']
    # Continuous volumes with indivisible discharge decisions.
    from scipy.optimize import milp,Bounds,LinearConstraint
    volumes=np.array(list(discharge.values()))
    excluded={(r['key'],'CHEM_CLEAN') for r in circuits
              if any(actual>limit for actual,limit in r['screen'].values())
              or not lab['lo']<=r['spent']<=lab['hi']}
    # The early rinse displaces spent cleaner. Route the entire stream to
    # licensed collection where the contaminant limit cannot be met.
    excluded.update((key,'DRAIN_RINSE') for key,_ in list(excluded))
    eligible=np.array([float(k not in excluded) for k in discharge])
    x=milp(-volumes,integrality=1,bounds=Bounds(0,eligible),constraints=LinearConstraint(volumes,0,lab['cap']*.99),options={'time_limit':15})
    sewer={k for k,on in zip(discharge,x.x) if on>.5}
    assert not sewer.intersection(excluded)
    used=sum(v for k,v in discharge.items() if k in sewer)
    assert used<=lab['cap']+1e-6
    costs['sewer_usd']=used/1000*lab['rate']
    costs['haul_usd']=(sum(discharge.values())-used)/1000*lab['haul']
    costs['chemicals_usd']=sum(row[9]*products[row[3]][9] for row in chem)
    costs['total_usd']=sum(costs.values())
    assert abs(sum(water.values())-sum(discharge.values())-sum(r['vs'] for r in circuits))<.01
    orders={}
    starts={}
    for c,k,a,*_ in events:starts.setdefault((c,k),a)
    for c,k,_,p,*tail in chem:
        if not tail[5]:continue
        lead=products[p][10]
        day=math.floor(starts[c,k]/24)-lead
        row=orders.setdefault(p,dict(product_id=p,packages=0,lead_days=lead,order_by_day=day))
        row['packages']+=tail[5]
        row['order_by_day']=min(day,row['order_by_day'])
    res=dict(cascade=links,skid_assignment={r['key']:r['skids'] for r in circuits},water_profile={d:v for d,v in water.items() if v},discharge_profile=dict(sewer_gal=used,haul_gal=sum(discharge.values())-used),power_check={r['key']:dict(panel=r['location'],connected_kw=r['power'],available_kw=r['maxkw']) for r in circuits},chemical_orders=list(orders.values()),cost=costs,comparison=dict(serial_usd=sum(baseline[1].values()),selected_usd=var,serial_late_hours=baseline[0][0],finish_h=finish))
    return res,events,discharge,sewer
