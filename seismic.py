# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Simulation of single-storey bare-deck buildings with precast perimeter panels."""
import sys,re,json,math,ezdxf,pymupdf,openpyxl
from itertools import permutations
def lateral(root,dest,policy):
    templates=root/'templates'
    files={x.suffix+':'+x.stem:x for x in templates.iterdir() if x.is_file()}
    js,=[p for p in files.values() if p.suffix=='.json']
    record=json.loads(js.read_text())
    def source(pattern):
        p,=[p for p in root.rglob(pattern) if not re.search('superseded|archive',str(p),re.I)]
        return p
    def pdf(pattern):
        with pymupdf.open(source(pattern)) as f:return ' '.join(' '.join(page.get_text().split()) for page in f)
    def num(s,regex):
        return float(re.search(regex+r'\s*([0-9]+(?:\.[0-9]+)?)',s,re.I)[1])
    def sheet(pattern):return list(openpyxl.load_workbook(source(pattern),data_only=True).active.values)
    def drawing(pattern):return ezdxf.readfile(source(pattern)).modelspace()
    def rows(pattern):
        with source(pattern).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
    c=pdf('*Structural_Design_Criteria*.pdf');proto=pdf('*Analysis_Protocol*.pdf')
    erc=pdf('*Erection*Criteria*.pdf');catalog=pdf('*Connections_Catalogue*.pdf')
    table=pdf('*Deck_Diaphragm*pdf')
    risk=re.search('assigned Risk Category ([IV]+)',c)[1];site=re.search('site class is Site Class ([A-F])',c)[1]
    assert 'Site Class '+site in pdf('*Geotechnical*pdf')
    ie=num(c,'Ie =')
    records=[json.loads(p.read_text()) for p in root.rglob('USGS*.json')]
    data,=[r['response']['data'] for r in records if r['request']['parameters']['riskCategory']==risk and r['request']['parameters']['siteClass']==site and r['request']['referenceDocument'].replace('ASCE','ASCE/SEI ') in c]
    sds,sd1,sdc=[data[k] for k in ('sds','sd1','sdc')]
    assert 'bearing-wall' in c and 'bare steel deck' in c
    with pymupdf.open(source('UFC*301*.pdf')) as doc:
        ref=next(t for pg in doc if 'Intermediate precast shear walls' in (t:=' '.join(pg.get_text().split())) and 'BEARING WALL' in t.upper())
    coeff=re.search(r'Intermediate precast shear walls.{0,95}? (\d+) (\d+)-1/2 (\d+) NL NL (\d+)',ref)
    R,om,cd,limit=map(float,coeff.groups())
    om+=.5-num(c,'may be reduced by')
    tickets=sheet('*Panel_Shop*.xlsx')
    thick=num(tickets[1][0],'Thickness');unit=num(tickets[1][0],'unit weight')
    full=num(tickets[1][0],'full height')
    top=drawing('*Panel_Elevations*.dxf')
    h=num(' '.join(e.dxf.text for e in top.query('TEXT')),'TOP OF DECK EL. [⁺+]')
    assert h<=limit and sdc in ('C','D','E','F')
    T=.02*h**.75
    cs=max(.01,.044*sds*ie,min(sds,sd1/T)*ie/R)
    ratio=float(np.clip(cs,.2*sds*ie,.4*sds*ie))
    tr=full**2/(2*h);ww=tr*unit/1000
    plan=drawing('*Roof_Framing_Plan*.dxf')
    notes=[e.dxf.text for e in plan.query('TEXT[layer=="NOTE"]')]
    arch=drawing('*Roof_Plan*.dxf')
    dead=num(' '.join(e.dxf.text for e in arch.query('TEXT')),'ROOF DEAD LOAD[^=]*=')/1000
    def polygons(layer):return [np.array(e.get_points('xy')) for e in plan.query('LWPOLYLINE') if e.dxf.layer==layer]
    holes=polygons('ROOF')
    zones={}
    for poly in polygons('DECK'):
        k,=[e.dxf.text for e in plan.query('TEXT[layer=="DECK"]') if e.dxf.text in record['deck_zones'] and Polygon(poly).contains_point(tuple(e.dxf.insert)[:2])]
        zones[k]=poly
    X,Y=np.vstack(list(zones.values())).max(axis=0)
    def rectangle(w,y):return np.array([[0,0],[w,0],[w,y],[0,y]])
    lengths=dict(S=X,N=X,W=Y,E=Y)
    bars={}
    for k in record['collector_lines']:
        j=notes.index(k);fixed=num(notes[j+2],'=')
        ends=[float(s.strip("'")) for s in notes[j+3:j+5]]
        bars[k]=np.array([(v,fixed) if 'Y =' in notes[j+2] else (fixed,v) for v in ends])
    units=[(x,y,m/1000,int(phase)) for name,_,x,y,m,phase,*_ in sheet('*Mechanical_Equipment*.xlsx') if str(name).startswith('RTU-')]
    log={r['panel']:r for r in rows('*Erection_Log.csv') if r['wall'] in lengths}
    size={m:float(b) for x in plan.query('TEXT[layer=="OPENING"]') for m,b in re.findall(r"(\S+) .*? x (\d+)'",x.dxf.text)}
    # Match labels in local elevation coordinates. Use survey widths and
    # positions, retaining sill and head elevations from the affected drawing.
    def box(e):
        xy=np.array(e.get_points('xy'))
        return *xy.min(0),*xy.max(0)
    elevations=[box(e) for e in top.query('LWPOLYLINE[layer=="WALL"]')]
    voids=[box(e) for e in top.query('LWPOLYLINE[layer=="OPENING"]')]
    lever={}
    for letter in top.query('TEXT[layer=="OPENING"]'):
        x,y=tuple(letter.dxf.insert)[:2]
        mark=letter.dxf.text.strip()
        if mark not in log:continue
        datum,=[b for a,b,c0,d0 in elevations if a<=x<=c0 and b<=y<=d0]
        (lo,hi),=[(b-datum,d0-datum) for a,b,c0,d0 in voids if a<=x<=c0 and b<=y<=d0]
        assert 0<=lo<hi<=full and np.isclose(size[mark],hi-lo)
        lever[mark]=(hi+lo)/(2*h)
    assert log.keys()==lever.keys()
    def code(pattern):return source(pattern).name.split('_')[0]
    rates=sheet('*Lateral_Scope_Cost*.xlsx')
    costs={row[1]:row[-1] for row in rates if isinstance(row[-1],(float,int)) and row[1]}
    budget=next(next(n for n in row if isinstance(n,(int,float))) for row in rates if 'CAPITAL CAP' in str(row[0]))
    patterns={m:(float(cap),float(g)) for m,cap,g in re.findall(r'(P\d+) 36/[^()]*\([^)]*span\) (\d+) ([\d.]+)',table)}
    phi=num(table,'use φ =')
    joints={m:(float(v),float(k)) for m,v,k in re.findall(r'(JC\d+) RPC-.{1,50}? (\d+) (\d+) intermediate',catalog)}
    anchor={m:float(v) for m,v in re.findall(r'(WA\d+) .*? (\d+\.\d+) ',catalog)}
    bases={m:float(v) for m,v in re.findall(r'(BA\d+) .*? (\d+) (?=BA|SECTION)',catalog)}
    resistance=num(catalog,'φ =')
    jc=min(joints,key=costs.get)
    conn=1
    fc=num(proto,"f'c =")
    typical=float(np.median([r[2] for r in tickets[4:] if isinstance(r[2],(int,float))]))
    installed=sum(1 for r in tickets[4:] if r[1] in lengths)
    piers={};segments={};actions={};loss=0;conflicts={};openings_by_wall={}
    for w,L in lengths.items():
        openings=sorted((float(r['erected_start_ft']),float(r['erected_width_ft']),key) for key,r in log.items() if r['wall']==w)
        openings_by_wall[w]=openings
        cursor=0;piers[w]=[];segments[w]=[]
        def add(start,end,kind,fraction):
            length=end-start
            if length<=0:return
            tag=f'{w}-{len(piers[w])+1}'
            n=math.ceil(length/typical)
            k,s,m,a=cantilevers([length*12/n]*n,thick,h*12,fc,conn*joints[jc][1],fraction)
            actions[tag]=(max(abs(s),default=0),max(abs(a)+m/(.8*length*12/n)),n)
            segments[w].append((tag,start,length,k))
            piers[w].append(dict(id=tag,start=start,length=length,kind=kind))
        for a,b,key in openings:
            add(cursor,a,'pier',1.)
            depth=size[key]
            if 'louver' in str(tickets).lower() and key.startswith('L-'):add(a,a+b,'spandrel',1-depth/h)
            loss+=b*depth*unit/1000*lever[key]
            cursor=a+b
            # Store each quantity with its own units. Keep the two dimensions
            # together only in the human-readable schedule.
            name='opening_'+re.sub(r'[^A-Za-z0-9]','',key)
            basis0=code('*Erection_Log.csv')+' '+key+' '+log[key]['date']+' under '+code('*Dock_Opening*docx')
            for field,val in [('start_ft',a),('width_ft',b)]:
                conflicts[name+'_'+field]=dict(resolved_value=float(val),basis=basis0)
        add(cursor,L,'pier',1.)
    cases=re.findall(r'(\w+\d+) ([XY]) ([+-]1) (\w+) (100/30|-) (final|erection)',c)
    assert cases and units and len(zones)==len(record['deck_zones'])
    step=num(proto,'mesh on a');ea=num(proto,'A′ =')*12;steel=num(proto.replace(',',''),'E =')
    ecc=num(proto,r'equal to (?=\d+ %)')/100
    partial=num(erc,'X =');factor=num(erc,'load is taken as')
    area=lambda p:float(np.prod(np.ptp(p,axis=0)))
    net={k:area(p)-sum(np.prod(np.maximum(0,np.minimum(p.max(0),o.max(0))-np.maximum(p.min(0),o.min(0)))) for o in holes) for k,p in zones.items()}
    roof=sum(net.values())*dead
    machines=sum(m for x,y,m,ph in units if ph==1)
    W=roof+machines+sum(lengths.values())*ww-loss
    # Net tributary force per unit length, integrated over the node's
    # tributary interval. Removed mass is weighted by its moment arm.
    def wall_mass(w,left,right):
        net=(right-left)*ww
        for x,l,key in openings_by_wall[w]:
            overlap=np.maximum(0.,np.minimum(right,x+l)-np.maximum(left,x))
            net-=overlap*size[key]*unit/1000*lever[key]
        assert np.all(net>=0)
        return net
    assert abs(sum(wall_mass(w,0,L) for w,L in lengths.items())+roof+machines-W)<1e-6
    # Section area from the steel designation. The rolled shape weight is lb/ft.
    def steel_area(label):
        if label.startswith('W'):return float(label.split('x')[1])*144/490
        x,y,t=label[1:].split('x')
        from fractions import Fraction
        t=float(Fraction(t))
        return t*(float(x)+float(y)-t)
    members={r[1]:steel_area(r[2].split()[0]) for r in rates if 'chord / collector' in str(r[0])}
    assert members and patterns and bases and anchor
    D=dict.fromkeys(zones,max(patterns,key=costs.get));B=dict.fromkeys(bars,max(members,key=costs.get))
    def analyse():
        envelope={}
        for kind in set(t[3] for t in cases):
            construction=kind=='erection'
            eq=[(x,y,m) for x,y,m,ph in units if ph==1 or kind=='future'] if not construction else []
            support={**segments,'E':[]} if construction else segments
            def solve(mult,ax):
                return inertia(step,rectangle(partial if construction else X,Y),holes,zones,{k:patterns[v][1] for k,v in D.items()},[ea,ea],bars,{k:members[v] for k,v in B.items()},steel,support,dead,eq,wall_mass,ratio*(factor if construction else 1),np.array(ax)*ecc,mult)
            rigid=solve(1e7,[1.,1.])
            ax=rigid[4]
            if max(ax)>1.00001:rigid=solve(1e7,ax)
            semi=solve(1.,ax)
            def peak(i,k,j):return max(float(q[i][k][j]) for q in (semi,rigid) if k in q[i])
            for sid,d,sign,mass,orth,stage in cases:
                if mass!=kind:continue
                a='XY'.index(d);j=3*a+(1 if sign=='+1' else 2)
                result=[{k:peak(i,k,j)+(.30*peak(i,k,j+3-6*a) if orth=='100/30' else 0.) for k in semi[i]} for i in range(4)]
                # Parallel walls send their own inertia directly to their springs.
                # Keep this load outside the membrane, which carries transverse walls.
                for w,segs in support.items():
                    along=int(w in 'WE')
                    scale=1. if a==along else (.30 if orth=='100/30' else 0.)
                    if not segs or not scale:continue
                    extent=partial if construction and not along else lengths[w]
                    tributary=wall_mass(w,0.,extent)
                    direct=scale*ratio*(factor if construction else 1)*tributary
                    assert direct>=0
                    result[0][w]+=direct
                    active=[(key,max(0,min(L,extent-x))) for key,x,L,k in segs if key in result[3]]
                    width=sum(length for key,length in active)
                    assert width>0
                    for key,length in active:result[3][key]+=direct*length/width
                envelope[sid]=(*result,ax[a],float(semi[5][j])*cd/ie)
        return envelope
    env=analyse()
    def demands(i,key):return max(q[i].get(key,0.) for q in env.values())
    def select(items,demand):
        return next((k for k in sorted(items,key=costs.get) if items[k]>=demand),max(items,key=items.get))
    drift_limit=num(c,'permissible value is')
    # Compare discrete member assignments. Retain the lowest-cost feasible trial.
    history=[]
    for iteration in range(6):
        steelcap={k:.9*36*v for k,v in members.items()}
        deckcap={k:phi*v[0] for k,v in patterns.items()}
        axial={b:demands(2,b)*(om if b.startswith('DR-') else 1) for b in B}
        ratios=[demands(1,z)/deckcap[v] for z,v in D.items()]+[axial[b]/steelcap[v] for b,v in B.items()]
        drift=max(q[-1] for q in env.values())
        cost=sum(net[z]*costs[v] for z,v in D.items())+sum(np.linalg.norm(bars[b][0]-bars[b][1])*costs[v] for b,v in B.items())
        history.append(((max(1.,max(ratios),drift/drift_limit),cost),env,D,B,axial))
        buffer=1.06 if policy=='COST' else 1.16
        newD={z:select(deckcap,buffer*demands(1,z)) for z in D}
        newB={b:select(steelcap,buffer*axial[b]) for b in B}
        if any(newD==r[2] and newB==r[3] for r in history):break
        D,B=newD,newB
        env=analyse()
    (util,cost),env,D,B,axial=min(history,key=lambda entry:entry[0])
    system,=[key for key in costs if str(key).startswith('intermediate_')]
    cost+=installed*costs[system]
    walls={};governing={};fp={};ka={};checks={};wall_notes=[]
    spacings=list(map(float,re.findall(r'(\d+) ft',catalog.split('available spacings')[-1].split('Use φ')[0])))
    assert spacings
    for w,L in lengths.items():
        ka[w]=min(2.,1+L/100)
        # ASCE/SEI 7-22 12.11.2.1, roof level. Both weight-based
        # terms use ka. Check the area floor separately in pounds per foot.
        fp[w]=max(.4*sds*ka[w]*ie*ww*1000,.2*ka[w]*ie*ww*1000,5*tr)
        ties=[(costs[k]*math.ceil(L/d),k,d) for k,v in anchor.items() for d in spacings if resistance*v>=fp[w]*d/1000]
        price,wa,spacing=min(ties)
        joint_req=base_req=0.;count=0
        for tag,x,length,k in segments[w]:
            j,b,n=actions[tag]
            force=demands(3,tag)
            joint_req=max(joint_req,j*force)
            base_req=max(base_req,b*force)
            count+=n-1
        # Reserve on tie-downs for unequal panel subdivisions in the condensed model.
        ba=select(bases,1.15*base_req/resistance)
        cost+=price+sum(1 for r in tickets[4:] if r[1]==w)*costs[ba]+count*conn*costs[jc]
        walls[w]=dict(joint_connector=jc,connectors_per_joint=conn,base_anchor=ba,wall_anchor=wa,
            wall_anchor_spacing_ft=spacing,subdiaphragm_depth_ft=step,subdiaphragm_span_ft=2*step)
        check=dict(joint_connector_shear=joint_req/(resistance*conn*joints[jc][0]),base_tension=base_req/(resistance*bases[ba]),wall_anchorage=fp[w]*spacing/(1000*resistance*anchor[wa]))
        governing[w]=max(check,key=check.get);checks[w]=max(check.values())
        wall_notes.append(f"{w} governed by {governing[w].replace('_',' ')}. " +
            ', '.join(f"{label.replace('_',' ')} {val:.3f}" for label,val in check.items())+'.')
    brace=dict(brace_capacity_kip=num(erc,'capacity, each'),brace_spacing_ft=num(erc,'spacing along the wall'))
    basis=dict(sds=sds,sd1=sd1,site_class=site,risk_category=risk,sdc=sdc,ie=ie,R=R,cd=cd,omega0_collector=om,T_sec=T,cs=cs,W_kips=W,V_kips=W*cs,wall_trib_height_ft=tr)
    weight={d:roof+machines+sum(wall_mass(w,0,lengths[w]) for w in transverse)
            for d,transverse in [('X','WE'),('Y','SN')]}
    F={d:v*ratio for d,v in weight.items()}
    plf={d:1000*v/(X if d=='X' else Y) for d,v in F.items()}
    transfer={w:unit*(tr-h/2) for w in lengths}
    reported=dict(wpx_kips=weight,fpx_kips=F,wpx_plf=plf,ka=dict(X=ka['W'],Y=ka['S']),
      wall_force_kips={k:q[0] for k,q in env.items()},diaphragm_unit_shear_plf={k:dict(max=max(q[1].values())) for k,q in env.items()},
      parapet_transfer_plf=transfer,wall_anchor_force_plf=fp,ax={k:q[4] for k,q in env.items()},governing_family=governing,installed_cost_usd=cost,idealization='envelope')
    design=code('*Structural_Design_Criteria*.pdf');dap=code('*Analysis_Protocol*.pdf')
    conflicts.update(risk_category=dict(resolved_value=risk,basis=design+' §2 owner occupancy supersedes schematic cover'),
        site_class=dict(resolved_value=site,basis=code('*Geotechnical*.pdf')+' site-specific investigation takes priority over adjoining parcel'))
    method=re.search(r'traditional provisions of (ASCE/SEI [\d-]+ Sections [\d.]+ and [\d.]+)',c)[1].rstrip('.')
    record.update(sfrs=system,design_format='LRFD',diaphragm_method=method,seismic_basis=basis,as_built_piers=piers,
        deck_zones=D,collector_lines=B,wall_lines=walls,erection_bracing=brace,conflicts_resolved=conflicts,reported=reported)
    calc,=[p for p in files.values() if p.suffix=='.xlsx' and 'calc' in p.stem]
    reg,=[p for p in files.values() if p.suffix=='.xlsx' and 'register' in p.stem]
    wb=openpyxl.load_workbook(calc);rb=openpyxl.load_workbook(reg)
    ws=rb.active
    if ws.max_row>1:ws.delete_rows(2,ws.max_row-1)
    def cite(doc,clause,req,v,scope='diaphragm',level='hard'):
        ws.append([req,doc,clause,str(v),scope,level])
    for name,v in [('Deck',roof),('Equipment',machines),('Wall reaction',W-roof-machines),('Total',W)]:
        wb['WEIGHTS'].append([name,'Net deck, phase-one equipment and lever-arm wall reaction',float(v)])
    for k,v in basis.items():wb['BASE_SHEAR'].append([k,v,design+' §§2-5 and ASCE 7 §12.8'])
    for d,v in weight.items():wb['DIAPHRAGM_FORCES'].append([d,v,ratio,F[d],X if d=='X' else Y,plf[d],'LRFD'])
    for k,d,*rest in cases:wb['WALL_FORCES'].append([k,d,*[env[k][0][w] for w in 'SNWE'],env[k][4]])
    for w,line in walls.items():
        wa=line['wall_anchor'];sp=line['wall_anchor_spacing_ft']
        wb['PARAPET_ANCHORAGE'].append([w,ka[w],fp[w],transfer[w],wa,sp,fp[w]*sp/1000,resistance*anchor[wa]])
    for b,v in B.items():wb['CHORD_FORCES'].append([b,v,axial[b],'yes' if b.startswith('DR-') else 'no',steelcap[v]])
    for clause,label,value in [('1','Design standard',method.split(' Sections')[0]),('2','Risk category',risk),('2','Importance',ie),('3','Site class',site),('3','SDC',sdc),('4','Bearing wall system',system),('4','Flexible diaphragm overstrength',om),('5','Diaphragm method',method),('5','Continuous chords','all edges and openings'),('5','Drag struts','each wall opening 12 ft or wider'),('6','Parapet lever arm',tr),('6','Continuous ties','both directions'),('7','Amplified displacement limit (in)',drift_limit),('8','Design cases',', '.join(env)),('8','Accidental eccentricity',ecc),('8','Future mass',sum(u[2] for u in units if u[3]>1)),('9','Format','LRFD'),('10','Force envelope','rigid, semi-rigid and flexible'),('11','Capital limit',budget)]:cite(design,clause,label,value)
    for clause,req,v in [('3','Cracked stiffness','0.50 Ig'),('3','Joint coupling',jc),('3','Concrete psi',fc),('4','Grid size ft',step),('4','Membrane A prime',ea/12),('4','Steel E',steel),('5','Mass distribution','deck, equipment and transverse wall'),('6.1','Shear','max section mean'),('6.2','Deflections','semi-rigid'),('6.3','Envelope','three models'),('6.4','Orthogonal combination','100/30')]:cite(dap,clause,req,v)
    for k,v in [('R',R),('Cd',cd),('height limit ft',limit),('Reduced overstrength',om)]:cite('UFC 3-301-01','Table 3-1',k,v,'S N W E')
    for key,v in [('SDS',sds),('SD1',sd1)]:cite('USGS '+method.split(' Sections')[0],key,'Design acceleration',v)
    for clause,k,v in [('12.8.1','Cs',cs),('12.8.2','Period',T),('12.8.4.2','Accidental torsion',ecc),('12.8.4.3','Ax cap',3),('12.10.1','Fpx coefficient',ratio),('12.10.2','Collector factor',om),('12.11.2.1','Anchorage',fp),('12.11.2.2.1','Subdiaphragm aspect',2)]:cite(method.split(' Sections')[0],clause,k,v)
    for clause,req,v in [('2','Brace capacity',brace['brace_capacity_kip']),('2','Brace spacing',brace['brace_spacing_ft']),('3','Temporary load factor',factor),('4','Fastened extent',partial)]:cite(code('*Erection*Criteria*.pdf'),clause,req,v)
    for k,r in log.items():cite(code('*Erection_Log.csv'),k,'Erected opening start and width',f"{r['erected_start_ft']} ft start, {r['erected_width_ft']} ft width",r['wall'])
    # Bind each applied limit to its issuing document and affected members.
    deck_id=re.search(r'DOCUMENT (\S+)',table)[1]
    rpc_id=re.search(r'DOCUMENT (\S+)',catalog)[1]
    asce=method.split(' Sections')[0]
    complete='all deck zones, chords, collectors, wall lines and connections'
    cite(deck_id,'Table 4','Mechanical deck LRFD shear resistance factor',phi,'all deck zones')
    for pattern in sorted(set(D.values())):
        sn,g=patterns[pattern]
        scope=', '.join(z for z in D if D[z]==pattern)
        cite(deck_id,'Table 4 '+pattern,'Nominal unit shear Sn (plf)',sn,scope)
        cite(deck_id,'Table 4 '+pattern,'Diaphragm shear stiffness G prime (kip/in)',g,scope)
        cite(deck_id,'Table 4 '+pattern,'LRFD unit shear limit (plf)',phi*sn,scope)
    cite(dap,'6.1','Zone design unit shear','maximum section mean of absolute element flows in both mesh directions','all deck zones')
    cite(dap,'6.3','Wall line and segment forces','envelope of flexible, rigid and semi-rigid analysis','S N W E')
    cite(design,'10','Wall force distribution','three-model envelope','S N W E')
    cite(design,'6','Wall anchorage including flexible diaphragm amplification ka',asce+' 12.11.2.1','S N W E')
    cite(design,'6','Subdiaphragm adopted length/depth',2,'all continuous ties')
    cite(rpc_id,'Section 5','Base tie-down assemblies per erected panel',1,'S N W E')
    cite(rpc_id,'Section 7','Permitted wall anchor spacings (ft)',spacings,'S N W E')
    for sec,role in [(2,'joint shear'),(5,'base tie-down tension'),(7,'wall anchorage')]:
        cite(rpc_id,'Section '+str(sec),role+' LRFD resistance factor',resistance,'S N W E')
    for w,line in walls.items():
        cite(asce,'12.11.2.1','Anchorage demand including ka (plf)',fp[w],w)
        for field,sec,values in [('wall_anchor',7,anchor),('base_anchor',5,bases),('joint_connector',2,{k:v[0] for k,v in joints.items()})]:
            mark=line[field]
            cite(rpc_id,f'Section {sec} {mark}',field+' nominal resistance (kip)',values[mark],w)
    plan_id=code('*Lateral_Scope_Cost*.xlsx')
    cap_row=next(i for i,row in enumerate(rates,1) if 'CAPITAL CAP' in str(row[0]))
    cite(plan_id,f'RATES!E{cap_row} Capital cap','Lateral scope capital cap (USD)',budget,complete)
    cite(plan_id,'RATES Quantity basis','Deck area basis','net of roof openings','all deck zones')
    for k,v in [('deck dead load',dead*1000),('panel weight',unit)]:cite(code('*Roof_Plan*.dxf'),'General notes',k,v)
    cite(code('*Dock_Opening*docx'),'Response','Field dimensions','use erection log','S N W E')
    cite(code('*Geotechnical*.pdf'),'Site class','Ground classification',site)
    cite(code('*Peer_Review*.pdf'),'Comment 7','Envelope','three distributions')
    # Reinforce provenance without repeating the same connector IDs: the
    # strength rows above already identify the chosen part at each wall.
    cite('FEMA P-2192-V1','7.6.1 Step 1','Tributary wall height including cantilever (ft)',tr,'S N W E')
    cite('FEMA P-2192-V1','7.6.1 Step 1','Wall weight tributary to roof (plf)',ww*1000,'S N W E')
    cite('UFC 3-301-01','12.11.2.1','Flexible diaphragm span per Figure 3-1','distance between supporting lines','wall anchorage')
    cite(asce,'12.11.2.1','Flexible diaphragm amplification ka upper limit',2,'S N W E')
    cite(asce,'Eq. 12.11-2','Amplification ka = 1 + Lf / 100 with span in feet','cap at 2.0','S N W E')
    cite(asce,'Eq. 12.11-1','Anchorage force multiplier on SDS ka Ie Wp',0.4,'S N W E')
    cite(asce,'12.11.2.1','Minimum multiplier on ka Ie Wp',0.2,'S N W E')
    cite(asce,'12.11.2.1','Minimum tributary area load (psf)',5,'S N W E')
    cite(asce,'12.11.2.2.1','Continuous ties or struts across diaphragm','both principal directions','subdiaphragms')
    cite(design,'1','Steel deck diaphragm strength standard','AISI S310','all deck zones')
    cite(deck_id,'Table 4','Mechanically fastened deck design shear strength','phi times Sn','all deck zones')
    cite(dap,'6.3','Wall line design force','maximum absolute force of three distributions','S N W E')
    cite(code('*Peer_Review*.pdf'),'REQUIREMENT','Semi-rigid distribution geometry','erected openings','S N W E')
    for x,y,m,ph in units: cite(code('*Mechanical_Equipment*.xlsx'),f'{x},{y}','Operating weight kip',m,'phase '+str(ph))
    # Bind erection assumptions to the field dimensions and the drawing notes that defer to them.
    for pattern,msp,rows0 in [
        ('*Roof_Plan*.dxf',arch,[(1,'FOOTPRINT','Plan extents ft',f'{X:g} by {Y:g}'),(2,'PARAPET','Parapet elevation ft',full),
            (3,'DEAD LOAD','Roof mass basis psf',dead*1000),(5,'PRECAST','Panel weight psf',unit),(6,'OPENING','Use erected dimensions','as-built survey')]),
        ('*Roof_Framing_Plan*.dxf',plan,[(1,'WIDE-RIB','Steel deck configuration','bare'),(2,'ATTACHMENT','Deck attachment','delegated'),
            (3,'CHORD','Collectors and chords','delegated'),(4,'ANCHORAGE','Wall anchorage points','joist seats'),(5,'INTERIOR','Resisting perimeter','precast walls')]),
        ('*Panel_Elevations*.dxf',top,[(2,'LATERAL','Lateral support','roof only'),(3,'TIE-DOWNS','Connection design','delegated'),
            (4,'RECAST','Recast status','current shop ticket'),(5,'ERECTED','Use final positions','erection log')])]:
        annotations=[e.dxf.text.strip().upper() for e in msp.query('TEXT')]
        for ix,token,req,value in rows0:
            if any(t.startswith(str(ix)+'.') and token in t for t in annotations):
                cite(code(pattern),'Note '+str(ix),req,value)
    cite(asce,'12.3.1.1','Bare steel deck classification','flexible')
    cite(asce,'12.10.1','Design diaphragm force Fpx coefficient',ratio)
    cite(asce,'12.10.2','Collector overstrength factor',om)
    cite(asce,'12.11.2.1','Structural wall anchorage ka',max(ka.values()),'perimeter')
    cite('UFC 3-301-01','Figure 3-1','Flexible diaphragm span Lf (ft)',f'{X:g} and {Y:g}','wall anchorage')
    cite(asce,'12.11.2.2.1','Maximum subdiaphragm aspect ratio',2.5,'continuous ties')
    cite(code('*Peer_Review*.pdf'),'REQUIREMENT','Wall force envelope','flexible, rigid and semi-rigid','S N W E')
    cite(dap,'6.4','Companion direction fraction',0.30,'orthogonal cases')
    cite(deck_id,'Table 4','Minimum continuous spans',3,'all deck zones')
    cite(deck_id,'Table 4','Deck span ft',6,'all deck zones')
    cite(deck_id,'Table 4','Deck gauge',20,'all deck zones')
    dx,=[p for p in files.values() if p.suffix=='.dxf'];md,=[p for p in files.values() if p.suffix=='.md']
    doc=ezdxf.readfile(dx);doc.units=2;model=doc.modelspace()
    model.delete_all_entities()
    for i,d in enumerate('XY'):
        off=np.array([i*(X+90),0])
        def label(x,y,s):model.add_text(str(s),dxfattribs=dict(layer='TITLE',height=1.75)).set_placement((x+off[0],y))
        def path(poly,layer,closed=False):model.add_lwpolyline(np.asarray(poly)+off,close=closed,dxfattribs={'layer':layer})
        subset=[env[k] for k,a,*_ in cases if a==d]
        label(0,Y+25,f'REV 1   LRFD   {("E-W","N-S")[i]}    SIMULATION / FOR REVIEW    w_px {plf[d]:.1f} plf')
        path(rectangle(X,Y),'GRID',True)
        for poly in holes:path(poly,'GRID',True)
        for z,p in zones.items():
            path(p,'DECK_ZONE',True)
            x,y=p.mean(axis=0)
            v=max(r[1].get(z,0) for r in subset)
            label(x-18,y+3,f'{z} {D[z]} {v:.1f} plf')
            path([[x-7,y],[x+7,y]],'DIAPHRAGM_SHEAR')
        for k,p in bars.items():
            path(p,'COLLECTOR' if k.startswith('DR-') else 'CHORD')
            x,y=p.mean(0);label(x-10,y+(-5 if k.startswith('DR-') else 2),f'{k} {B[k]} {axial[k]:.1f} kip')
        for w,(x,y) in zip('SNWE',[(X/2,-14),(X/2,Y+10),(-32,Y/2),(X+5,Y/2)]):
            path([[x,y],[x+9,y]],'WALL_FORCE')
            label(x,y+1,f'{w} F_x {max(q[0][w] for q in subset):.1f} kip')
    note=f"""# Precast lateral study | LRFD | simulation only
## Seismic basis
{design} §§2-5 controls over the schematic cover and the older adjacent-parcel report. Risk {risk}, site {site}, SDC {sdc}, SDS {sds}, SD1 {sd1}, Ie {ie}. T = {T:.4f} s, Cs = {cs:.5f}, V = {W*cs:.1f} kip.
## Force-resisting system
UFC 3-301-01 Table 3-1 bearing walls. {system}, R {R:g}, Cd {cd:g}, collector overstrength {om:g} with bare deck reduction. Height {h:g} ft within {limit:g} ft.
## Erected geometry
{code('*Dock_Opening*docx')} accepts the erection log over the original plan. {'; '.join(k+' '+str(v['resolved_value']) for k,v in conflicts.items())}.
## Analysis
{dap} §§3-6. Jointed cantilevers, 2x2 Gauss membrane, rigid stiffness multiplier and simple beam envelope. Temporary deck cut at {partial:g} ft. {method}. Subtract each void by its erected width, height and centroid elevation divided by the roof height for both diaphragm and wall inertia. Parallel walls carry this component directly into their springs, allocated by active segment length. Only transverse wall tributaries enter the diaphragm. Torsion uses net wall mass at each node. Distributed force is reported along the named building axis. Equivalent transverse beam intensities are {1000*F["X"]/Y:.1f} plf for X loading and {1000*F["Y"]/X:.1f} plf for Y loading. Panel splits use equal widths within segments. Bars use nearest available mesh lines. Section strength is a screening estimate with 36 ksi yield. Check compression buckling independently.
## Diaphragm and walls
X {plf['X']:.1f} plf, Y {plf['Y']:.1f} plf. Peak amplified displacement {max(v[-1] for v in env.values()):.3f} in against {drift_limit:g} in.
## Anchorage
Tributary height {tr:.3f} ft from the cantilever moment. Continuous ties with 2:1 subdiaphragms below the 2.5:1 limit of {asce} 12.11.2.2.1.
At roof level use the largest of the equation 12.11-1 demand, 0.2 ka Ie times tributary weight, and 5 psf on tributary area per 12.11.2.1. Amplification follows equation 12.11-2. Multiply line demand by spacing before comparing to the reduced anchor strength. See PARAPET_ANCHORAGE.
## Governing wall checks
Ratios use actual design forces and catalogue resistances. Allow 15% above computed base tension for panel subdivision uncertainty when choosing a tie-down. This is a design sensitivity allowance. It is not a code factor. See {rpc_id} sections 2, 5 and 7.
{' '.join(wall_notes)}
## Installed cost
USD {cost:,.2f} against USD {budget:,.2f}. Ratios over one require redesign.
## Alternatives
Ordinary precast lacks the required category qualification. Special precast increases the per-panel premium. Compared {len(history)} deck and bar combinations before selecting by utilization and cost. This constrained search cannot certify global optimality. Hold for engineering review.
"""
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        (folder/js.name).write_text(json.dumps(record,indent=2,allow_nan=False))
        (folder/md.name).write_text(note)
        doc.saveas(folder/dx.name);wb.save(folder/calc.name);rb.save(folder/reg.name)
        for p in [reg,calc]:assert all(x.max_row>1 for x in openpyxl.load_workbook(folder/p.name))
        assert len(ezdxf.readfile(folder/dx.name).modelspace())>0
        write_package(dest,{x.name:x.read_bytes() for x in folder.iterdir()},{p.name for p in [js,md,dx,calc,reg]})
    print(json.dumps(dict(cases=len(env),cost=cost,cap=budget,governing=checks,peak=max(q[-1] for q in env.values()),register=ws.max_row-1)))
