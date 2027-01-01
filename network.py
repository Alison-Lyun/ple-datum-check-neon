# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Generate discrete options, solve a shared catalogue and verify thermal interactions."""
def wire_options(d,r,tray_n,rise):
    # Grounding lookup covers only breaker bands exercised by this simulator.
    bands=[(20,'12'),(60,'10'),(100,'8'),(200,'6'),(300,'4'),(400,'3'),(500,'2'),(600,'1'),(800,'1/0'),(1000,'2/0'),(1200,'3/0'),(1600,'4/0'),(2000,'250 kcmil')]
    ground=next(size for limit,size in bands if limit>=r.oc)
    out=[]
    for sets in range(1,r.maxset+1):
        for mat in ('CU','AL'):
            first=None
            for i,size in enumerate(d.sizes):
                if i>r.maxsize:break
                if sets>1 and i<d.sizes.index('1/0') or mat=='AL' and i<d.sizes.index('4'):continue
                cmil,od,res,xp,xs,a60,a75,a90,f60,f75,f90=d.table[mat,size]
                alpha=.00393 if mat=='CU' else .00403
                rac=res/304.8*(1+70*alpha)/(1+55*alpha)
                if r.free:
                    resistance=1/(math.pi*od*.0254*14)
                    sun=.6*d.sun*od*.0254*resistance
                    raw=math.sqrt(max(0,90-r.ambient-sun)/(rac*resistance*(1+.06*(tray_n-3))))
                elif r.bank:
                    b=d.banks[r.bank]
                    ri=3.5/(2*math.pi)*math.log(od*1000/math.sqrt(cmil))
                    rd=6/(2*math.pi)*math.log(b.do/b.di)+.4
                    re=d.soil/(2*math.pi)*math.log(4*b.L/b.do)
                    rb=(d.concrete-d.soil)/(2*math.pi)*math.log(4*b.L/b.db)
                    raw=math.sqrt(max(0,90-r.ambient-rise)/(r.ccc*rac*(ri+rd+re+rb)))
                else:raw=a90*math.sqrt((90-r.ambient)/60)*min(1,math.sqrt(3/r.ccc))
                cap=min(raw,(f60 if r.term==60 else f75) if r.free else (a60 if r.term==60 else a75))
                if cap*sets+1e-6<r.design:continue
                if first is None:first=cmil
                need=d.table['CU',ground][0]*cmil/first
                egc=next((s for s in d.sizes if d.table['CU',s][0]>=need-.01),None)
                if not egc:continue
                g=d.table['CU',egc][1]
                def fits(inner):
                    return (r.ccc*od**2+g**2)<=.4*inner**2 and not (r.ccc==2 and 2.8<=inner/od<=3.2)
                race=''
                if not r.free and not r.bank:
                    race=next((k for k,v in sorted(d.diameter.items()) if k>=d.trade[size] and fits(v)),None)
                    if race is None:continue
                if r.bank and not fits(b.di):continue
                react=xp if r.bank or r.free else xs
                volts=(2 if r.ph==1 else math.sqrt(3))*r.vd*r.length/1000*(res*r.pf+react*math.sqrt(1-r.pf**2))/sets
                idx=1 if mat=='CU' else 4
                quantity=r.length*sets
                conductor=[quantity*(r.ccc*d.prices[size][j+idx]+d.prices[egc][j+1]) for j in range(2)]
                terminal=[2*sets*d.prices[size][j+7] for j in range(2)]
                conduit=[quantity*v for v in d.conduit.get(race,[0,0])]
                ledger=[conductor,terminal,conduit]
                cost=sum(map(sum,ledger))
                out.append(Row(series=r.k,sets=sets,size=size,mat=mat,egc=egc,race=race,cap=cap,res=res,x=react,
                    volts=volts,pct=volts*100/r.v,cost=cost,ledger=ledger,feet=quantity*(r.ccc+1),
                    # Maximum neighbour heating at design current before this
                    # particular option loses its corrected ampacity.
                    room=(90-r.ambient-(r.design/sets)**2*r.ccc*rac*(ri+rd+re+rb)) if r.bank else 0,
                    tray=(r.ccc*od+g)*sets if r.free else 0,heat=r.ccc*(r.load/sets)**2*rac,
                    reason='voltage drop and common stock' if cmil>first else ('termination' if cap<raw else 'thermal ampacity')))
    return out

def assign_ducts(d,selected):
    result={};rise={}
    for bank,b in d.banks.items():
        group=[k for k,c in d.circuits.items() if c.bank==bank]
        if not group:continue
        ids=list(b.pos)
        counts=[selected[k].sets for k in group]
        interact=np.zeros((len(ids),len(ids)))
        for i,(x,y) in enumerate(b.pos.values()):
            for j,(u,v) in enumerate(b.pos.values()):
                if i!=j:interact[i,j]=d.soil/(2*math.pi)*math.log(math.hypot(x-u,y+v)/math.hypot(x-u,y-v))
        best=None
        def arrangements(remaining,groups):
            if not groups:
                yield []
                return
            for pick in itertools.combinations(remaining,groups[0]):
                for rest in arrangements([i for i in remaining if i not in pick],groups[1:]):yield [pick]+rest
        ceilings=[selected[k].room for k in group]
        for t,allocation in enumerate(arrangements(list(range(len(ids))),counts)):
            if t>=30000:break
            loads=np.zeros(len(ids))
            for k,pick in zip(group,allocation):loads[list(pick)]=selected[k].heat
            temp=interact@loads
            peaks=[max(temp[list(pick)]) for pick in allocation]
            key=(max(0,max(t-u for t,u in zip(peaks,ceilings))),max(peaks),sum(peaks))
            if best is None or key<best[0]:best=key,allocation,peaks
        for k,pick,peak in zip(group,*best[1:]):
            result[k]=[ids[j] for j in pick]
            rise[k]=float(peak)
    return result,rise

def solve_count(d,policy,tray_count):
    cc=d.circuits
    rise=defaultdict(float)
    larger=set(d.sizes[d.sizes.index('1/0'):])
    discount=float(d.discount)/100
    threshold=float(d.threshold.replace(',',''))
    rejected=set()
    def signature(o):return o.series,o.sets,o.mat,o.size
    def solve(options):
        cols=[];penalties=[];constraints=[]
        def variable(cost):
            penalties.append(cost)
            return len(penalties)-1
        stock={s:variable(.001) for s in sorted(larger)}
        def limit(v,cap,low=-np.inf):constraints.append((v,low,cap))
        limit({i:1 for i in stock.values()},5)
        groups={}
        for k,opts in options.items():
            if not opts:raise ValueError('no candidates for '+k)
            ids=[]
            for o in opts:
                i=variable(o.cost-discount*sum(o.ledger[0])+(.01 if policy=='COST' else 100)*o.pct)
                ids.append(i)
                cols.append((i,o))
                if o.size in stock:limit({i:1,stock[o.size]:-1},0)
            groups[k]=ids
            limit({i:1 for i in ids},1,1)
        limit({i:o.tray for i,o in cols if o.tray},.9*d.tray)
        limit({i:o.sets*cc[o.series].ccc for i,o in cols if cc[o.series].free},tray_count,tray_count)
        for key,b in d.banks.items():limit({i:o.sets for i,o in cols if cc[o.series].bank==key},len(b.pos))
        for k,r in cc.items():
            limit({i:o.pct for i,o in cols if o.series in r.path},3 if r.feed else 5)
            if not r.feed:limit({i:o.pct for i,o in cols if o.series==k},5 if r.fire else 3)
            if r.fire:limit({i:o.pct*(r.lock/r.vd if o.series==k else 1) for i,o in cols if o.series in r.path},15)
        # Only forbid the jointly infeasible set, keeping each conductor
        # available with other neighbours on the next network solve.
        for bad in sorted(rejected):
            limit({i:1 for i,o in cols if signature(o) in bad},len(bad)-1)
        n=len(penalties)
        a=np.zeros((len(constraints),n))
        for j,(values,_,_) in enumerate(constraints):
            for i,v in values.items():a[j,i]=v
        res=milp(np.array(penalties),integrality=np.ones(n),bounds=Bounds(0,1),constraints=LinearConstraint(csc_matrix(a),[v[1] for v in constraints],[v[2] for v in constraints]),options={'time_limit':12,'mip_rel_gap':.0001})
        if res.x is None:return None
        return {o.series:o for i,o in cols if res.x[i]>.5}
    for step in range(32):
        options={k:wire_options(d,c,tray_count,rise[k]) for k,c in cc.items()}
        selected=solve(options)
        if selected is None:
            return None
        ducts,actual=assign_ducts(d,selected)
        good=True
        for k,t in actual.items():
            old=selected[k]
            current=next((o for o in wire_options(d,cc[k],tray_count,t) if (o.sets,o.size,o.mat)==(old.sets,old.size,old.mat)),None)
            if not current:
                good=False
                rejected.add(tuple(sorted(signature(selected[j]) for j in cc if cc[j].bank==cc[k].bank)))
            else:selected[k]=current

        if good:
            for k,o in selected.items():
                o.total=sum(selected[u].pct for u in cc[k].path)
                assert o.total<=(3.0001 if cc[k].feed else 5.0001)
            if sum(o.feet for o in selected.values())<threshold and discount:
                discount=0
                continue
            return selected,ducts,actual,discount,tray_count
    return None

def optimize(d,policy):
    counts={0}
    for r in d.circuits.values():
        if r.free:counts={n+r.ccc*j for n in counts for j in range(1,r.maxset+1)}
    options=[]
    for count in sorted(counts):
        result=solve_count(d,policy,count)
        if result:
            selection,_,_,discount,_=result
            value=sum(o.cost-discount*sum(o.ledger[0]) for o in selection.values())
            if policy=='RESERVE':value+=100*sum(o.pct for o in selection.values())
            options.append((value,result))
    if not options:raise ValueError('no feasible network')
    return min(options,key=lambda x:x[0])[1]
