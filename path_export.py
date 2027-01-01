# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Emit an auditable options study. All design outputs are for simulation only."""
def overhead(line,z):
    # Search horizontal and vertical alignments beyond the congested zone.
    a,b=line.coords[0],line.coords[-1]
    candidates=[line]
    for dx in [-60,-40,40,60]:
        candidates.append(LineString([a,(a[0]+dx,a[1]),(a[0]+dx,b[1]),b]))
    choices=[]
    for l in candidates:
        if not l.is_simple or l.intersection(z['BLDG'].buffer(-.1)).length or l.intersects(z['TREE']):continue
        for p,q in zip(l.coords,list(l.coords)[1:]):
            outside=LineString([p,q]).difference(z['AREA-CONGESTED'].union(z['AREA-CRANE']).buffer(5))
            for part in getattr(outside,'geoms',[outside]):
                if part.length<l.length*.5+80:continue
                start=l.project(Point(part.coords[0]))+35
                end=l.project(Point(part.coords[-1]))-35
                if start<end:choices.append((l.length-(end-start)*.8,l,(start,end)))
    if choices:return min(choices,key=lambda c:c[0])[1:]
    return line,(line.length*.1,line.length*.9)

def pole_positions(line,extent,z):
    a,b=extent
    def safe(s):
        point=line.interpolate(s)
        return (z['PAVEMENT'].distance(point)>=6.1 and z['BLDG'].distance(point)>=25
                and z['CHANNEL'].distance(point)>28 and all(not z[k].intersects(point) for k in ('TREE','RAIL')))
    if not safe(a) or not safe(b):return []
    n=math.ceil((b-a)/280)
    result=[a]
    for i in range(1,n):
        x=a+i*(b-a)/n
        feasible=[x+d for d in range(-80,81) if 60<=x+d-result[-1]<=299 and b-x-d<=299*(n-i) and safe(x+d)]
        if not feasible:return []
        result.append(min(feasible,key=lambda s:abs(s-x)))
    return result+[b]

def detail(wb,k,line,spans,cab,stations,inside,oh,roads,poles):
    size,n,trade,cap,d,w,current,diam=cab
    if inside:spans=[(0,line.length,inside,None,1,n,trade,0,'N','','none',0,'N')]
    if oh:
        spans=[(start,end,*row[2:]) for row in spans for start,end in
               (zip(poles,poles[1:]) if row[2]=='OH' else [row[:2]])]
    for i,(a,b,method,cover,rows,cols,duct,spare,*rest) in enumerate(spans,1):
        xy='; '.join(f'{x:.4f},{y:.4f}' for x,y in substring(line,a,b).coords)
        wb['Segments'].append([k,i,method,xy,cover,rows,cols,duct,spare,'',*rest])
    stops=[(0,'START')]
    for i,s in enumerate(stations,1):
        uid=f'{k}-MH{i}'
        p=line.interpolate(s)
        wb['Structures'].append([k,uid,'MH',p.x,p.y,None,0,'N','box',0])
        stops.append((s,uid))
    if oh:
        a,b=oh
        count=len(poles)-1
        for i,s in enumerate(poles):
            p=line.interpolate(s)
            uid=f'{k}-P{i+1}'
            end=i in (0,count)
            wb['Structures'].append([k,uid,'RISER_POLE' if end else 'POLE',p.x,p.y,50 if substring(line,a,b).intersects(roads) else 45,int(end),'Y' if end else 'N','none',0])
            if end:stops.append((s,uid))
    stops.append((line.length,'END'))
    stops.sort()
    ratio=diam/d
    correction=1+(4/3)*(d/(diam-d))**2 if ratio>=2.8 else 1/math.sqrt(1-(d/(diam-d))**2)
    def pull(path,start,finish):
        mu=.4 if inside else .35
        t=100
        pressure=0
        def bend(radius):
            nonlocal t,pressure
            t*=math.exp(correction*mu*math.pi/2)
            pressure=max(pressure,t/radius*((3*correction-2)/3 if ratio>=2.8 else correction/2))
        if start:bend(3)
        for j,(a,b) in enumerate(zip(path,path[1:])):
            if j:bend(3 if inside else 25)
            t+=math.dist(a,b)*correction*mu*3*w
        if finish:bend(3)
        return t,pressure
    for i,((a,first),(b,last)) in enumerate(zip(stops,stops[1:]),1):
        if oh and (a,b)==oh:continue
        path=list(substring(line,a,b).coords)
        left,right=first=='START' or '-P' in first,last=='END' or '-P' in last
        t,pressure,p,q=min((*pull(path,left,right),first,last),(*pull(path[::-1],right,left),last,first))
        wb['Pulls'].append([k,f'{k}-{i}',p,q,b-a,t,pressure,ratio,300/ratio**2])

def reconcile(root,findings,refs,params,standard):
    """Reconcile dated tender records with the independent schedules and geometry."""
    import csv
    appendix=locate(root,'Attachment*Wage*.txt')
    decision=locate(root,'Labor_Unit*.xlsx').parent
    current=locate(decision,'*.txt')
    def version(f):
        return re.search(r'([A-Z]{2}\d+)_Mod(\d+)',f.stem,re.I).groups()
    code,rev=version(current)
    orig,old=version(appendix)
    if orig==code and int(rev)>int(old):
        date=next(v for m,v in re.findall(r'(?m)^\s*(\d+)\s+(\d\d/\d\d/\d{4})',current.read_text(errors='replace')) if m==rev)
        findings.append(['Attachment J-3 Wage Determination '+code,'Modification history',f'Attachment J-3 uses Mod {old} but {code} Modification {rev} was published {date} before bid opening.',f'Use {code} Mod {rev} for wages and fringes under 29 CFR 1.6 and RFP 2.1.'])
        refs.append(('29 CFR Part 1','1.6','Wage determination at bid opening',f'{code} Modification {rev}, {date}'))
    area=book(root,'Government_Estimate*.xlsx')['Summary']
    factor=next(x[2] for x in area.values if 'Area Cost Factor' in str(x[1]))
    used=params['area_cost_factor_applied']
    if factor!=used:
        findings.append(['Government Estimate Template','Summary lines 2-3',f'Area cost factor (ACF) {factor} duplicates location adjustment on locally priced detailed takeoffs.',f'Do not apply MILCON ACF. Use {used:.2f} per UFS 3-701-01 4-1.1, RFP 3.1.'])
        refs.append(('UFS 3-701-01','4-1.1','No area cost factor on bottom-up local quantities',f'ACF = {used:.2f}'))
    geo=readpdf(root,'GEO-*.pdf')
    summary=dict(re.findall(r'(?m)^(B-\d+)\n[^\n]+\n[\d. -]+\n([ABC])$',geo.split('Table 2 - Summary')[-1]))
    for log in sorted(root.rglob('B-*.csv')):
        rows=list(csv.reader(log.open()))
        layers=[r for r in rows if len(r)>4 and r[0][:1].isdigit() and r[2].startswith(('S','G'))]
        if not layers:continue
        name=dict((r[0],r[1]) for r in rows if len(r)==2).get('boring_id')
        if summary.get(name)!='B':continue
        top,base,kind=layers[0][:3]
        findings.append(['GEO-24-0117 Geotechnical Report','Table 2 '+name,f'{name}: Type B summary conflicts with granular {kind} from {top} to {base} ft in the boring log.',f'Apply Type C where excavation enters this layer or extends below groundwater. IEDS 4.12, 29 CFR 1926 Subpart P Appendix A.'])
    site=locate(root,'C-*_Site*.dxf')
    tags=[e.dxf.text for e in ezdxf.readfile(site).modelspace() if e.dxftype()=='TEXT']
    for r in csv.DictReader(locate(root,'*Tree*csv').open()):
        tree=r['tree_id']
        if r['status'].lower()=='retain' and not any(tree in t for t in tags):
            findings.append([site.stem,'Trees layer '+tree,f'{tree} absent from site plan but retained in arborist survey at ({r["x_ft"]}, {r["y_ft"]}).',f'Use survey. Protect {tree} with {r["dbh_in"]} ft radius per IEDS 4.14.'])
    seen=set()
    for r in csv.DictReader(locate(root,'*Utility*csv').open()):
        tag=r['utility_id']
        if tag in seen or r['type'].lower()!='water':continue
        seen.add(tag)
        for t in tags:
            m=re.search(r'TOP OF PIPE APPROX (\d+) IN',t)
            if m and tag in t and float(m[1])!=float(r['top_of_pipe_depth_in']):
                findings.append([site.stem,'Water main '+tag,f'{tag} drawing top of pipe depth {m[1]} in conflicts with SUE utility survey {r["top_of_pipe_depth_in"]} in.',f'Use survey depth {r["top_of_pipe_depth_in"]} in per IEDS 1.3 and confirm by potholing.'])
                break
    for doc,section,topic,rule in [
        ('29 CFR 1926 Subpart P','Appendix A','Classify by weakest exposed material','Granular or submerged soil Type C'),
        ('29 CFR 1926 Subpart P','1926.652(a)(1)','Protection against cave-ins','Trench shield for depth >= 5 ft'),
        ('29 CFR 1926 Subpart P','1926.651(h)','Water accumulation precautions','Control water below groundwater elevation'),
        ('Labor Unit Database','Notes 1-2','Adjust legacy crew productivity and pulling hours','67/80 then 0.85 for mechanical pull units'),
        ('UFC 3-550-01','3-11.2.1','Primary underground distribution','Concrete encased ductbank'),
        ('UFC 3-550-01','3-11.1.2','Primary cable','15 kV shielded, 133 percent insulation'),
        ('UFC 3-550-01','Appendix B','Bored crossing','HDPE SDR 11'),
        ('UFGS 33 71 02','3.7.1','Ground ductbank','4/0 AWG bare copper'),
        ('UFC 3-501-01','3-2.11','Cable pulling calculation','Check tension and sidewall bearing pressure per pull'),
        ('UFGS 33 71 02','3.3','Pull limits','Use approved cable submittal'),
        ('UFGS 26 20 00','3.1.8','Cable tray supports','6 ft spacing'),
        ('UFC 3-740-05','13-4','Midpoint escalation',params['escalation_factor'])]:
        refs.append((doc,section,topic,rule))

def corridor_package(root,dest,mode,source):
    wb=openpyxl.load_workbook(locate(root,'*TEMPLATE*.xlsx'))
    rfp=readpdf(root,'RFP*.pdf')
    units,p,bond,hdd,jack,quote,months=inputs(root,wb,rfp)
    rates=wb['LaborRates']
    report=['# Distribution study','Screening estimate only. Verify access, protection, pulling geometry and site clearance before use.','## Loaded labor basis, USD per hour']
    for k,_,_,base,f,tax,_ in list(rates.values)[1:]:report.append(f'- {k} {base*(1+tax/100)+f:.2f}')
    report+=['## Equipment rates, USD per hour']+[f'- {r[0]} {r[-1]:.2f}' for r in list(wb['EquipmentRates'].values)[1:]]
    est=[]
    factor=(1+p['jooh_pct']/100)*(1+p['hooh_pct']/100)*(1+p['profit_pct']/100)
    findings=[]
    old=dict(re.findall(r'\n([\w-]+)\n51P PICKUP (\d+) A',readpdf(root,'*One-Line*.pdf')))
    plan=readpdf(root,'*Installation_Electrical*.pdf')
    refs=[('UFC 3-550-01','3-11.2.2','Spare capacity and separation','1/3 vacant'),('UFC 3-550-01','3-11.6','Calculated pull spacing','600 ft maximum'),('UFC 3-550-01','3-11.5.5','Air Force manhole setbacks','50 ft to paving, 200 ft to fueling'),('UFC 3-520-01','Table 3-1','Protect indoor MV','raceway or enclosed tray'),('UFGS 33 71 02','3.7.4','Rail crossing','steel carrier'),('UFGS 33 71 02','3.7.9','Encasement','concrete'),('UFC 3-740-05','11-2.2','Profit weighting',p['profit_pct']),('UFS 3-701-01','Table 4-2','Interpolate midpoint',p['escalation_factor']),('UFC 3-740-05','13-3.2','Apply supervision after contingency',p['sioh_pct']),('29 CFR 1926','Subpart P','Shield deep excavations','5 ft')]
    standard=plan.splitlines()[1].split('  ')[0]+' Rev '+re.search(r'Revision (\d+)',plan)[1]
    reconcile(root,findings,refs,p,standard)
    for key,line in re.findall(r'\n([1245]\.\d+) ([^\n]+)',plan):
        refs.append((standard,key,' '.join(line.split()[:6]),' '.join(re.findall(r'\b\d+(?:\.\d+)?\b',line))))
    for sec,rule,v in [('3.2','Base wage burden plus fringe','crew average'),('3.3','Equipment operating cost','crew hours'),('3.4','Waste and price adjustment','9.5% tax'),('3.6','Overhead factors','9.5% job, 4.5% home'),('3.7','Conduit count and earthwork','volume basis')]:
        refs.append((locate(root,'RFP*.pdf').stem,sec,rule,v))
    for j,(doc,key,topic,val) in enumerate(refs,1):wb['Register'].append([f'R{j}',doc,key,topic,val,'distribution'])
    rooms=list(book(root,'*Ceiling*.xlsx')['Ceiling Space'].values)[2:]
    for k,f,line,inside,sections,cab,ground,z in circuits(root,rfp,mode):
        if f in old and int(old[f])!=cab[6]:findings.append(['One-line diagram',f,f'{old[f]} A vs {cab[6]} A',f'Settings schedule governs at {cab[6]} A'])
        spans=chambers(line,z,sections,True) if not inside else []
        options=[]
        if inside:
            space=min(r[6] for r in rooms if isinstance(r[6],(int,float)) and line.intersection(box(*r[1:5])).length>0)
            types={'RMC':(space>=6,'5.1'),'EMT':(300*(cab[4]/4.334)**2<=40,'5.1'),'TRAY-EN':(space>=18,'5.1'),'TRAY-LD':(False,'5.1')}
        else:
            aerial,extent=overhead(line,z)
            poles=pole_positions(aerial,extent,z)
            allowed=bool(poles) and not substring(aerial,*extent).intersects(z['AREA-CONGESTED'].union(z['AREA-CRANE'])) and cab[6]<=196
            types={'CEDB':(True,'4.2'),'UEDB':(False,'4.2'),'DBC':(False,'4.2'),'HDD':(False,'4.3'),'OH':(allowed,'4.1')}
        for typ,(ok,clause) in types.items():
            path=aerial if typ=='OH' else line
            nodes=spans if typ not in ('OH','HDD') else []
            if typ=='OH' and ok:
                nodes=chambers(substring(path,0,extent[0]),z,[],True) if extent[0]>200 else []
                if path.length-extent[1]>200:
                    nodes.extend(extent[1]+i for i in chambers(substring(path,extent[1],path.length),z,[],True))
            items,subs,parts=takeoff(typ,path,sections,cab,ground,z,nodes,hdd,jack,extent if typ=='OH' else None)
            rows=list(cost_lines(items,subs,units))
            for row in rows:wb['Takeoff'].append([k,typ,*row])
            values=[sum(r[i] for r in rows) for i in range(3,8)]
            price=sum(values[1:])*factor
            options.append((price,typ,ok,path,nodes,parts,values,clause))
        winner=min(o for o in options if o[2])
        detail(wb,k,winner[3],winner[5],cab,winner[4],winner[1] if inside else None,extent if winner[1]=='OH' else None,z['PAVEMENT'],poles if winner[1]=='OH' else [])
        est.append((k,cab,options,winner))
    amount=sum(w[0] for _,_,_,w in est)
    limits=[0,1e5,4e5,2e6,2.5e6,math.inf]
    premium=sum(max(0,min(amount,b)-a)*rate/1000 for a,b,rate in zip(limits,limits[1:],bond))
    p['bond_rate_pct']=premium*(1+max(0,months-12)*.01)*100/amount
    for key,v in p.items():wb['Markups'].append([key,v])
    for k,cab,options,winner in est:
        report.extend([f'## {k} recommended {winner[1]}','|Type|Allowed|Basis|Length ft|Labor hours|Total USD|USD/ft|','|---|---|---|---:|---:|---:|---:|'])
        for price,typ,ok,path,nodes,parts,values,clause in options:
            i=wb['Alternatives'].max_row+1
            total=price*(1+p['bond_rate_pct']/100)*p['escalation_factor']*(1+p['contingency_pct']/100)*(1+p['sioh_pct']/100)
            expressions=['SUM(G@:J@)','K@*Markups!B2/100','SUM(K@:L@)*Markups!B3/100','SUM(K@:M@)*Markups!B4/100','SUM(K@:N@)*Markups!B5/100','SUM(K@:O@)*(Markups!B6-1)','SUM(K@:P@)','Q@*Markups!B7/100','(Q@+R@)*Markups!B8/100','SUM(Q@:S@)','T@/E@']
            wb['Alternatives'].append([k,typ,'Y' if ok else 'N',standard+' '+clause,path.length,*values,*['='+s.replace('@',str(i)) for s in expressions],'Y' if typ==winner[1] else 'N'])
            report.append(f'|{typ}|{ok}|{standard} {clause}|{path.length:.2f}|{values[0]:.2f}|{total:.2f}|{total/path.length:.2f}|')
            if typ==winner[1]:
                wb['Items'].append([k,typ,cab[0],cab[1],'1/0' if typ=='OH' else '',cab[6],min(cab[3],196) if typ=='OH' else cab[3],path.length,total,total/path.length])
    td=readpdf(root,'*Cable_Data*.pdf')
    approved=readpdf(root,'*APPROVED*.pdf')
    limits=[re.search(r'pressure[^\n]{0,65}?([\d,]+) lb/ft',doc,re.I) for doc in [td,approved]]
    if all(limits):findings.append(['Cable data','Sidewall pressure',limits[0][1]+' vs '+limits[1][1]+' lb/ft','Apply approved limit '+limits[1][1]+' lb/ft'])
    for i,r in enumerate(findings,1):wb['Findings'].append([f'F{i}',*r])
    report.extend(['## Limitations','Cable ratings use sampled nearest bore conditions. Verify the crossing profiles, fire separations, air ratings, fuel factors and pull limits before acceptance. Excluded options are indicative prices.'])
    for sh in wb:
        sh.freeze_panes='B2'
        sh.auto_filter.ref=sh.dimensions
        for col in sh.columns:sh.column_dimensions[col[0].column_letter].width=min(62,max(14,max(len(str(c.value)) for c in col)+2))
    data=io.BytesIO()
    wb.save(data)
    names=re.findall(r'`([a-z_]+\.(?:xlsx|md))`',source.read_text())
    files={next(s for s in names if s.endswith('.xlsx')):data.getvalue(),next(s for s in names if s.endswith('_report.md')):'\n'.join(report)}
    write_package(dest,files,files.keys())
    print(json.dumps({w.title:w.max_row-1 for w in wb}))
