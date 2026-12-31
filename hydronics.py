# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Recover circulation sets and solve their parallel pump operating points."""
def friction(gpm,id_in,length,e,k=0,legs=1):
    diam=id_in/12
    area=math.pi*diam**2/4
    v=gpm/(60*7.48051948*area*legs)
    reyn=v*diam/1.08e-5
    inv=7
    for _ in range(18):inv=-2*math.log10(e/(diam*3.7)+2.51*inv/reyn)
    f=1/inv**2 if reyn>=2000 else 64/reyn
    return v,reyn,f*(length/diam+k)*v*v/(2*32.174)

def trace_circuits(root,fleet,mode):
    pipes={str(r[0]):r for r in rows(root,'schedules/*Pipe*.xlsx')}
    parts={r[0]:r for r in rows(root,'schedules/*Equipment*.xlsx')}
    valves={r[0]:r for r in rows(root,'schedules/*Valve*.xlsx')}
    panels={r[0]:r[5] for r in rows(root,'site/*Power*.xlsx')}
    rough=office(next(root.glob('specs/*Hydronic*.docx')))
    eps={k:lookup(k+r'[^\n]*?\s+(0\.\d+)',rough) for k in ['Carbon steel','Galvanized steel','Copper','Temporary lay-flat']}
    stat={}
    groups={}
    for f in sorted(root.glob('drawings/*.dxf')):
        if 'SUPERSEDED' in f.name.upper():continue
        lines=[]
        tags=[]
        for entity in ezdxf.readfile(f).modelspace():
            if entity.dxftype() not in ('TEXT','MTEXT'):continue
            text=entity.dxf.text
            if 'TIE-IN EL.' in text:base=lookup(r'EL\. ([+-]?\d+)',text)
            if 'HIGH POINT EL.' in text:
                stat[re.search(r'AV-(\w+)-',text)[1]]=lookup(r'EL\. ([+-]?\d+)',text)-base
            if entity.dxf.layer=='P-LINE-TAG':lines.append(pipes[re.search(r'-(\d+)-',text)[1]])
            if text in parts:tags.append(parts[text])
            if text in valves and lines:
                valve=valves[text]
                groups[valve[3]]=(lines,tags,valve)
                lines,tags=[],[]
    certs=set()
    for r in csv.DictReader(next(root.glob('commissioning/*Test*csv')).open()):
        if r['result']=='PASS' and any(root.glob('commissioning/'+r['chart_record']+'*.pdf')):
            certs.add(valves[r['circuit_tie_in'].split()[0]][3])
    for key,(lines,tags,v) in sorted(groups.items()):
        metal=' '.join([r[5] for r in lines]+[r[4] for r in tags]).lower().replace('aluminium fin (dry)','')
        desc=' '.join(r[1] for r in tags).lower()
        bypass=[r[0] for r in tags if 'temporary bypass' in r[-1].lower()]
        live=[r for r in tags if r[0] not in bypass]
        volumes=[7.48051948*math.pi*(r[6]/24)**2*r[7]*r[8] for r in lines]
        vf=sum(volumes)+sum(r[3] for r in live)
        vs=sum(volumes)+sum(r[3] for r in tags)
        limit=4 if ('heat exchanger' in desc or 'cold-plate' in desc) else 3.28
        governing=max(lines,key=lambda r:r[6]**2*r[8])
        flow=math.ceil(limit*60*7.48051948*math.pi*(governing[6]/24)**2*governing[8]*100)/100
        def hydraulics(r):
            e=next(x for k,x in eps.items() if k.lower() in r[5].lower())
            return friction(flow,r[6],r[7],e,r[9],r[8])
        velocity,reyn,_=hydraulics(governing)
        head=stat[key]+sum(hydraulics(r)[2] for r in lines if r[8]==1)+sum(r[5]*(flow/r[6])**2 for r in live)
        candidates=[]
        for n in range(1,len(fleet)+1):
            for skids in itertools.combinations(sorted(fleet),n):
                power=sum(fleet[s]['load'] for s in skids)
                if power>panels[v[5]]:continue
                q=flow/n
                if any(q>fleet[s]['curve'][-1,0] for s in skids):continue
                req=head+max(friction(q,fleet[s]['hose'],300,eps['Temporary lay-flat'])[2] for s in skids)+11*(q/600)**2
                avail=min(float(np.interp(q,*fleet[s]['curve'].T)) for s in skids)
                rent=sum(fleet[s]['rental'] for s in skids)
                candidates.append(((max(0,req-avail),rent if mode=='COST' else req-avail,-(avail-req)),skids,power,req,avail))
        _,skids,power,req,avail=min(candidates)
        yield dict(key=key,location=v[5],tag=v[0],tested=key in certs,flow=flow,leg=str(governing[0]),diam=governing[6],velocity=velocity,reyn=reyn,head=req,available=avail,power=power,maxkw=panels[v[5]],skids=skids,vf=vf,vs=vs,copper='copper' in metal,neutral=any(t in metal for t in ('galvanized','aluminium','aluminum')),eta=.45 if 'manifold bank' in desc or 'coil bank' in desc else .62,bypass=bypass,lines=[str(r[0]) for r in lines])
