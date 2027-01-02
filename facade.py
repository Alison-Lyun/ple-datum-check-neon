# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Read IFC precast schedules, pressure band studies and diaphragm plan layers."""
from pathlib import Path
import pymupdf,ezdxf,openpyxl,ifcopenshell,math,re,json,sys,csv,tempfile
from ifcopenshell.util.element import get_psets
from xml.etree.ElementTree import fromstring
from zipfile import ZipFile
def study(root,dest,policy):
    def src(pattern):
        p,=[p for p in root.rglob(pattern) if not any(v in str(p).lower() for v in ('archive','superseded'))]
        return p
    def pdf(pattern):
        with pymupdf.open(src(pattern)) as doc:return ' '.join(' '.join(page.get_text().split()) for page in doc)
    def num(t,pat):
        m=re.search(pat+r'\s*([0-9]+(?:\.[0-9]+)?)',t,re.I)
        if not m:raise ValueError(pat)
        return float(m[1])
    def book(pattern):return openpyxl.load_workbook(src(pattern),data_only=True)
    c=pdf('*Structural_Design_Criteria*.pdf')
    wt=pdf('*Boundary*Wind*.pdf');ts=pdf('*Topographic*Wind*.pdf')
    ahj=pdf('*AHJ*Letter*.pdf');alta=pdf('*Site_Survey*.pdf').replace(',','')
    conn=pdf('*Connection_Vendor*.pdf').replace(',','')
    scan=pdf('*Scan_Report*.pdf');spec=pdf('*Submittal*pdf')
    owner=' '.join(fromstring(ZipFile(src('*Owners*docx')).read('word/document.xml')).itertext()).replace(',','')
    sc=re.findall(r'\b(W\d+) (\d+) deg \(\w+\) (\d+) - (?:full pressure|torsional) ([-+]0\.\d+|-)',c)
    assert sc and 'ASD' in c
    V=num(ahj,'Basic wind speed V');zg=num(alta,'BM-2 [0-9.]+ [0-9.]+')
    risk=re.search(r'Risk Category ([IV]+)\b',ahj)[1]
    exposure=re.search(r'Exposure Category ([A-D])\b',ahj)[1]
    standard=re.search(r'ASCE(?:/SEI)? [0-9]+-[0-9]+',ahj)[0]
    if 'Exposure Category '+exposure not in c or 'Enclosure classification: enclosed' not in c:
        raise ValueError('Check exposure and enclosure before using the net pressure model')
    Kzt=num(ts,'Kzt =');decay=num(c,r'exp\(-');Ke=math.exp(-decay*zg);Kd=num(c,'Kd =')
    scale=num(c,r'q\(z\) =')
    kz=num(c,r'Kz\(z\) =')
    gradient=num(c,r'Kz\(z\) = [0-9.]+ \* \(z /')
    alpha=num(c,r'Kz\(z\) = [0-9.]+ \* \(z / [0-9.]+\)\^\(2/')
    zmin=num(c,'z not taken less than')
    wind_factor=num(c,r'load combination (?=[0-9.]+W)')
    dead_factor=num(c,r'ASD combination (?=[0-9.]+D)')
    density=num(c,'unit weight (?=[0-9.]+ pcf)')
    shear_factor=num(c,r'\+ (?=[0-9.]+ h / \(G A\))')
    drift_limit=num(c,r'must not exceed (?=[0-9.]+ in,)')
    reduction=num(c,'line loads factored by')
    eccentricity=max(abs(float(e)) for *_,e in sc if e!='-')
    def pressure(z):return scale*kz*(max(z,zmin)/gradient)**(2/alpha)*Kzt*Kd*Ke*V**2
    model=ifcopenshell.open(str(src('*.ifc')))
    h=get_psets(model.by_type('IfcSlab')[0])['Pset_RoofCommon']['TopOfDeckElevationFt']
    assert abs(h-num(scan,'Top of deck bearing is'))<.05
    q=pressure(h)
    bands={s:(int(lo),int(hi)) for s,lo,hi in re.findall(r'(B\d+) = (\d+) to (\d+) ft',wt)}
    factors=np.array([1 if typ=='1' else reduction for _,az,typ,e in sc])*wind_factor
    cp={(r['patch_id'],int(r['azimuth_deg'])):float(r['cp']) for r in csv.DictReader(src('*Cp*csv').open())}
    dxf=ezdxf.readfile(src('*Roof_Framing_Plan*.dxf')).modelspace()
    shapes=[];walls={};zones={};bars={};grids=[]
    for ent in dxf:
        layer=ent.dxf.layer
        if ent.dxftype()=='LWPOLYLINE' and layer=='S-DECK-ZONE':
            poly=np.array(ent.get_points('xy'));shapes.append(poly)
        if ent.dxftype()=='LINE':
            ends=np.array([tuple(ent.dxf.start)[:2],tuple(ent.dxf.end)[:2]])
            if layer=='S-GRID':grids.append(ends)
            if layer in ('S-CHORD','S-COLL'):pair=ends
        if ent.dxftype()=='TEXT':
            key=ent.dxf.text.strip()
            if re.fullmatch('Z[0-9]+',key):zones[key]=poly
            if re.fullmatch(r'[CKO]-\w+',key):
                bars[key]=pair
                if key.startswith('C-'):walls[key[2:]]=pair
    boundary=shapes[0];holes=[p for p in shapes[1:] if not any(p is z for z in zones.values())]
    W,H=boundary.max(axis=0)
    twists=[]
    for sid,az,typ,e in sc:
        axis=int(int(az)%180==0)
        twists.append((axis,(0 if e=='-' else float(e))*(W if axis else H)))
    Ec=num(c,'Ec =');G=num(c,'G =')*Ec;minleg=num(c,'leg narrower than')
    panels={};legs=[];loads=defaultdict(list);changes=[]
    for obj in model.by_type('IfcWall'):
        prop=get_psets(obj)['Pset_PrecastPanel']
        def ft(k):return round(prop[k+'Mm']/304.8,5)
        mark=prop['PanelMark'];wall=prop['WallLine'];top=ft('TopElevation')
        lo=ft('StartStation');hi=ft('EndStation');t=round(prop['ThicknessMm']/25.4,4)
        openings=[]
        for rel in obj.HasOpenings:
            op=get_psets(rel.RelatedOpeningElement)['Pset_OpeningCommon']
            openings.append(tuple(round(op[k+'StationMm']/304.8,5) for k in ('Start','End')))
            if 'field' in op['Provenance'].lower():changes.append(mark)
        left=lo
        for j,(right,nextleft) in enumerate(sorted(openings)+[(hi,hi)]):
            if right-left>=minleg:
                L=12*(right-left)
                k=1/((12*h)**3/(3*Ec*t*L**3/12)+shear_factor*12*h/(G*t*L))
                legs.append([f'{mark}-{j+1}',mark,wall,left,right,right-left,t,top,k])
            left=nextleft
        panels[mark]=(wall,hi-lo,t,top)
        force=np.zeros(len(sc))
        for name,(a,b) in {**bands,'P':(h,top)}.items():
            coeff=np.array([cp[mark+'-'+name,int(az)] for _,az,_,_ in sc])
            force+=coeff*(pressure(top) if name=='P' else q)*(b*b-a*a)/(2*h)
        loads[wall].append((lo,hi,force*factors*(1 if wall[0] in 'SW' else -1)/1000))
    # Reduce the integrated patch reactions to one resultant per unit wall length.
    # Use the same line load for the FEM, spreadsheet and calculation sheets.
    for wall,(p0,p1) in walls.items():
        axis=int(p0[0]==p1[0])
        lo,hi=sorted((p0[axis],p1[axis]))
        pieces=sorted(loads[wall],key=lambda item:item[0])
        assert np.allclose([lo]+[b for a,b,v in pieces],[a for a,b,v in pieces]+[hi])
        total=sum((b-a)*v for a,b,v in pieces)
        loads[wall]=[(lo,hi,total/(hi-lo))]
    piers=[(r[2],(r[3]+r[4])/2,r[8]) for r in legs]
    def data(sheet):return list(sheet.values)[1:]
    def notes(wb):return ' '.join(str(r[1]) for r in data(wb['Notes']))
    deck=book('*Diaphragm*Manual*.xlsx');chord=book('*Chord*Schedule*.xlsx');frame=book('*Joist*Schedule*.xlsx')
    omega=num(notes(deck),'omega_d =');adjust=num(notes(deck),"multiply the tabulated G' by")
    special=re.search(r'deck zone (Z\d+)',notes(frame))[1]
    steel=num(c.replace(',',''),'Es =')
    ea=[steel*r[4]/r[2] for r in data(frame['Framing'])][::-1]
    cap=num(owner,r'capped at \$')
    costlb=num(notes(chord),r'Installed cost is \$')
    embed=num(conn,'shear of');base=num(conn,'design shear of');tie=num(conn,'uplift capacity of')
    embedcost=num(conn,r'Installed cost is \$');tiecost=num(conn,r'Installed cost is \$(?=\d+ per panel)')
    decks=sorted(data(deck.worksheets[0]),key=lambda r:r[6]);steelwork=sorted(data(chord.worksheets[0]),key=lambda r:r[2])
    sizes=[float(v) for v in re.findall(r'L\d H = ([\d.]+) ft',c)]
    def evaluate(sz,D,B):
        return solve_field(sz,boundary,holes,zones,{z:v[5]*(adjust if z==special else 1) for z,v in D.items()},ea,
            {**bars,**walls},{k:v[1] for k,v in B.items()},steel,piers,loads,twists)
    def choose(v,rows,capacity):
        return next((r for r in rows if capacity(r)>=v),max(rows,key=capacity))
    def connections(res):
        forces=defaultdict(lambda:np.zeros(len(sc)))
        for leg,v in zip(legs,res['piers']):forces[leg[1]]+=v
        out={};worst=0
        for mark,(wall,length,t,top) in panels.items():
            V=max(abs(forces[mark]))
            resisting=dead_factor*length*top*t/12*(density/1000)*length/2
            need=max(0,(V*h-resisting)/length)
            worst=max(worst,need/tie,V/(base*length))
            out[mark]=(max(2,1+math.ceil(length/num(conn,"not more than")),math.ceil(V/embed)),'yes' if need>0 else 'no')
        return out,worst
    def prices(r,D,B,cn):
        costs=[('deck '+z,r['zones'][z][0],d[6]) for z,d in D.items()]
        costs+=[('steel '+b,np.linalg.norm(bars[b][1]-bars[b][0])*v[2],costlb) for b,v in B.items()]
        costs+=[('embeds',sum(a for a,b in cn.values()),embedcost),('tie-downs',sum(b=='yes' for a,b in cn.values()),tiecost)]
        return [(name,float(qty),rate,float(qty*rate)) for name,qty,rate in costs]
    best=None
    for margin in ([1.08,1.01,1.25] if policy=='RESERVE' else [1.01,1.08,1.25]):
        D=dict.fromkeys(zones,decks[len(decks)//2]);B=dict.fromkeys(bars,steelwork[2])
        seen=set()
        for it in range(6):
            key=tuple(x[0] for x in [*D.values(),*B.values()])
            if key in seen:break
            seen.add(key)
            r=evaluate(sizes[1],D,B)
            cn,violation=connections(r);costs=prices(r,D,B,cn)
            cost=sum(x[3] for x in costs)
            ratios=[r['zones'][z][1]*omega/d[4] for z,d in D.items()]+[max(r['forces'][b])/min(d[3:5]) for b,d in B.items()]
            rank=(sum(v>1.00001 for v in ratios),max(1,max(ratios)),max(1,violation),max(1,r['drift'].max()/drift_limit),cost)
            if best is None or rank<best[0]:best=rank,D,B,r,cn,costs
            B={b:choose(max(vals)*margin,steelwork,lambda v:min(v[3:5])) for b,vals in r['forces'].items()}
            D={z:choose(peak*omega*margin,decks,lambda v:v[4]) for z,(area,peak) in r['zones'].items()}
            while len(set(D.values()))>int(num(owner,'not more than')):
                options=sorted(set(D.values()),key=lambda row:row[4])
                _,lo,hi=min((sum(r['zones'][z][0] for z in D if D[z]==a)*(b[6]-a[6]),a,b) for a,b in zip(options,options[1:]))
                D={z:hi if a==lo else a for z,a in D.items()}
    # A stiff collector can concentrate more reaction than a short pier can take.
    # Vary continuity and the adjoining panel stiffness, then trim cost.
    def test(D,B):
        nonlocal best
        if len(set(D.values()))>num(owner,'not more than'):return
        r=evaluate(sizes[1],D,B)
        cn,v=connections(r);costs=prices(r,D,B,cn)
        cost=sum(x[3] for x in costs)
        ratios=[r['zones'][z][1]*omega/d[4] for z,d in D.items()]+[max(r['forces'][b])/min(d[3:5]) for b,d in B.items()]
        rank=(sum(a>1.00001 for a in ratios),max(1,max(ratios)),max(.96,v),max(.96,r['drift'].max()/drift_limit),cost)
        if rank<best[0]:best=rank,D,B,r,cn,costs
    for sweep in range(2):
        rank,D,B,r,cn,costs=best
        for b in sorted(bars,key=lambda name:-max(r['forces'][name])):
            for section in (steelwork[-1],steelwork[0]):
                test(best[1],{**best[2],b:section})
        for z in sorted(zones,key=lambda name:-r['zones'][name][1]):
            demand=best[3]['zones'][z][1]*omega
            light=choose(demand*1.025,decks,lambda v:v[4])
            for section in (light,decks[-1]):
                test({**best[1],z:section},best[2])
        if best[0]==rank:break
    rank,D,B,r,cn,costs=best
    levels=[evaluate(sizes[0],D,B),r,evaluate(sizes[2],D,B)]
    # A single mesh may hide a local uplift peak even when global reactions converge.
    panels_by_level=[]
    for trial in levels:
        demand=defaultdict(lambda:np.zeros(len(sc)))
        for leg,v in zip(legs,trial['piers']):demand[leg[1]]+=v
        panels_by_level.append(demand)
    proposed={}
    for mark,(wall,length,t,top) in panels.items():
        limit=dead_factor*length*top*t/12*(density/1000)*length/2
        moment=max(np.max(np.abs(d[mark])) for d in panels_by_level)*h
        proposed[mark]=(cn[mark][0],'yes' if moment>0.90*limit else 'no')
    budget=prices(r,D,B,proposed)
    extra_ties=0
    if sum(v[-1] for v in budget)<=cap:
        extra_ties=sum(proposed[k]!=cn[k] for k in proposed)
        cn,costs=proposed,budget
        rank=(*rank[:-1],sum(v[-1] for v in costs))
    wb=book('*lateral_schedule*emplate.xlsx')
    def put(name,*row):wb[name].append(list(row))
    for z,d in D.items():put('DeckZones',z,d[0],d[5]*(adjust if z==special else 1),d[4]/omega,r['zones'][z][0],d[6]*r['zones'][z][0])
    for b,v in B.items():
        length=np.linalg.norm(bars[b][1]-bars[b][0])
        put('ChordSchedule',b,v[0],length,length*v[2]*costlb)
    for leg in legs:put('Piers',*leg,*cn[leg[1]])
    for i,(sid,*_) in enumerate(sc):
        for w in walls:
            load=sum((b-a)*p[i] for a,b,p in loads[w])/np.linalg.norm(walls[w][1]-walls[w][0])
            put('ShearWalls',sid,w,1000*abs(load),abs(r['wall'][w][i]))
        for (w,f),v in r['samples'].items():put('Diaphragm',sid,w,f,v[i])
        for b,v in r['forces'].items():put('Chords',sid,b,v[i])
        for a,axis in enumerate('XY'):put('Drift',sid,axis,r['drift'][a,i])
    for i,level in enumerate(levels):put('Convergence','L'+str(i+1),sizes[i],level['elements'],level['shear'],abs(level['wall']['W'][0]))
    for row in costs:put('Cost',*row)
    conv=abs(1-r['wall']['W'][0]/levels[-1]['wall']['W'][0])
    screen=max(p[3] for p in panels.values())
    scanpts=np.loadtxt(src('*Roof_Line_Scan*.ply'),skiprows=10,usecols=(0,1,2))
    assert np.any(abs(scanpts[:,2]-screen)<.10)
    design=src('*Structural_Design_Criteria*.pdf').name.split('_')[0]
    vendor=src('*Connection_Vendor*.pdf').name.split('_')[0]
    def code(pattern):
        path=src(pattern)
        name=path.name.split('_')[0]
        if path.suffix=='.dxf':return name+' Rev '+path.stem.split('Rev')[-1]
        return name
    rr=book('constraint_register*emplate.xlsx')
    def cite(doc,clause,requirement,value='',units='',items='whole roof'):
        rr['Register'].append([doc,clause,requirement,str(value) if value!='' else 'applied',units or 'rule',items])
    for clause,req,value,units in [
        ('2','risk category',risk,'class'),('3.1','strength input','wind','basis'),('3.2','lateral action','wind only','basis'),
        ('3.3','ASD reporting',f'{wind_factor:g}W','combination'),('4.1','exposure',exposure,'class'),('4.1','internal pressure cancels','enclosed','class'),
        ('4.2','minimum height',zmin,'ft'),('4.2','directionality',Kd,'factor'),('4.2','pressure coefficient',scale,'factor'),
        ('4.3','governing topographic factor Kzt','site-specific study','basis'),('4.4','decay magnitude',decay,'per ft'),('4.5','azimuths and torsion','all','cases'),
        ('5.1','independent panels','no joint transfer','basis'),('5.2','elastic modulus',Ec,'ksi'),('5.2','shear modulus ratio',G/Ec,'ratio'),('5.2','density',density,'pcf'),
        ('5.3','as built model','current','geometry'),('5.4','minimum pier width',minleg,'ft'),('5.5','cantilever shear compliance',shear_factor,'factor'),
        ('5.6','panel shear','sum of legs','basis'),('5.7','base shear','vendor','capacity'),('5.8','stability',f'{dead_factor:g}D + {wind_factor:g}W','ASD'),
        ('6.1','reference height','panel top for parapet','pressure'),('6.2','full panel patch','band','geometry'),
        ('6.3','gross area','include openings','pressure'),('6.4','sum roof reactions per wall length','p A z / h','line load'),('6.5','normal','inward','load'),
        ('6.6','pressure reduction',reduction,'factor'),('6.6','eccentricity',eccentricity,'fraction'),
        ('7.1','manufacturer catalogue deck type per zone',1,'type'),('7.2','ASD capacity','nominal divided by safety factor','basis'),
        ('7.3','adjust stiffness','span only','basis'),('8.1','allowable stress','ASD','basis'),('8.2','relative displacement',drift_limit,'in'),
        ('8.3','pier movement','h/400','limit'),('9.1','analysis','grid origin at building grid origin','procedure'),('9.2','steel modulus',steel,'ksi'),
        ('9.2','Gauss quadrature','2 x 2','points'),('9.3','axial bars','every interval','mesh'),('9.4','springs','nearest node','support'),
        ('9.5','line loads','consistent hat functions','distribution'),('9.6','recovery','element centre','shear'),
        ('9.7','reaction convergence',5,'percent'),('9.7','report level','L2','mesh'),
        ('10.1','member continuity','full length','chords'),('10.2','check axial tension and compression','KRS-CH allowable values','ASD'),('10.3','collector tension and compression at notch and well','KRS-CH allowable values','ASD'),
        ('11.1','calculation sheet portrait','8.5 x 11','in'),('11.2','both directions','plan','drawing'),('11.2.1','quarter stations','0.25 0.50 0.75','fractions'),
        ('11.3','reported schedule agreement','7.5','percent')]:cite(design,clause,req,value,units)
    for i,step in enumerate(sizes):cite(design,'9.1','refinement interval',step,'ft','L'+str(i+1))
    for clause,req,value,unit in [('2.1','embed shear',embed,'kip'),('2.3','embed maximum spacing',8,'ft'),('2.3','minimum embeds',2,'each'),
        ('2.4','embed cost',embedcost,'USD'),('3.1','base connection',base,'kip/ft'),('4.2','tie uplift',tie,'kip'),('4.3','pair rate',tiecost,'USD')]:
        cite(vendor,clause,req,value,unit,'panels')
    for pattern,clause,req,value,unit in [
        ('*AHJ*pdf','1','referenced loads',standard,'standard'),('*AHJ*pdf','2','risk category',risk,'class'),
        ('*AHJ*pdf','2','basic speed',V,'mph'),('*Topographic*pdf','4','topographic multiplier',Kzt,'factor'),
        ('*Site_Survey*pdf','1','benchmark elevation',f'{zg:.2f}','ft'),('*Scan_Report*pdf','3','deck',h,'ft'),
        ('*Scan_Report*pdf','4','typical parapet',min(p[3] for p in panels.values()),'ft'),('*Scan_Report*pdf','5.2','screen top',screen,'ft'),
        ('*Boundary*Wind*pdf','4','wind azimuth','from north clockwise','direction'),('*Boundary*Wind*pdf','5','wall bands','full length','geometry'),
        ('*Boundary*Wind*pdf','6.1','pressure sign','positive inward','convention'),('*Boundary*Wind*pdf','6.3','net parapet','both faces','pressure'),
        ('*Boundary*Wind*pdf','6.4','internal pressure','excluded','scope'),('*Owners*docx','4.4','deflection',drift_limit,'in'),
        ('*Owners*docx','4.6','maximum deck types',num(owner,'not more than'),'types'),('*Owners*docx','4.7','installed limit',f'{cap:.0f}','USD'),
        ('*Diaphragm*Manual*xlsx','Note 2','strength divisor',omega,'factor'),('*Diaphragm*Manual*xlsx','Note 4','short span',adjust,'multiplier'),
        ('*Chord*Schedule*xlsx','Note 4','installed steel',costlb,'USD/lb'),('*Joist*Schedule*xlsx','Note 2','mechanical span',4,'ft')]:
        cite(code(pattern),clause,req,value,unit)
    for i,title in enumerate(['building grid in feet','one archive','one workbook with a worksheet per schedule','calculation and basis','DXF plan views in feet covering both ASD directions','register'],3):
        cite('Spec 01 33 00 Submittal Procedures','1.'+str(i),title)
    for pattern,clause,req,value,unit in [
        ('*Chord*Schedule*xlsx','Note 1','full strength splice','continuous','detail'),
        ('*Chord*Schedule*xlsx','Note 2','chord and collector capacities','ASD','direct'),
        ('*Chord*Schedule*xlsx','Note 3','member bracing',5,'ft'),
        ('*Diaphragm*Manual*xlsx','Note 3','rib orientation','perpendicular','joists'),
        ('*Diaphragm*Manual*xlsx','Note 5','erected deck','including fasteners','USD/sf'),
        ('*Scan_Report*pdf','5.1','screen integral with precast','solid','panel'),
        ('*Scan_Report*pdf','5.3','screen porosity','solid','panel'),
        ('*Owners*docx','4.3','mechanical screen','north','side'),
        ('*Topographic*pdf','5','preliminary factor','superseded','revision'),
        ('*Boundary*Wind*pdf','7','patch coefficients','per azimuth','table')]:
        cite(code(pattern),clause,req,value,unit)
    cite(design,'1','governing lateral case','wind governs both directions','lateral')
    cite(design,'2','governing code and load standard','2021 IBC and '+standard,'code')
    cite(design,'9.8','verification','VE-1','example')
    cite('Spec 01 33 00 Submittal Procedures','1.2','reporting units','plf, kips, inches','US')
    # Distinguish authoritative geometry and schedules from old fabrication data.
    issue=code('*Transmittal*.pdf')
    for ix,topic in enumerate(['governing structural criteria','wind study','pressure coefficients','topographic study',
        'current federated geometry and openings','surveyed parapets','roof plan','exterior elevations','deck and steel layout'],1):
        cite(issue,'Note '+str(ix),topic,'issued','status')
    cite(code('*Owners*docx'),'4.7','installed chord and collector rate',costlb,'USD/lb')
    cite(design,'12','as-built panel and opening geometry',src('*.ifc').stem.replace('_',' '),'IFC')
    cite(code('*AHJ*pdf'),'3','diaphragm analysis','semi-rigid','model')
    cite(code('*AHJ*pdf'),'2','exposure category',exposure,'class')
    cite(code('*Site_Survey*pdf'),'1','ground elevation for Ke',f'BM-2 at {zg:.2f}','ft NAVD 88')
    cite(code('*Topographic*pdf'),'4. Result','Kzt for every height and azimuth',Kzt,'dimensionless')
    cite(code('*Boundary*Wind*pdf'),'3','coefficient reference','velocity pressure at roof height','basis')
    cite(code('*Boundary*Wind*pdf'),'6.2','re-entrant corner','patch pressures','wall')
    for k,topic,value in [(1,'typical joist spacing',5),(3,'girder spacing',40)]:
        cite(code('*Joist*Schedule*xlsx'),'Note '+str(k),topic,value,'ft')
    cite(code('*Joist*Schedule*xlsx'),'Note 4','axial stiffness','chord areas','geometry')
    cite(code('*Diaphragm*Manual*xlsx'),'Note 1','cover width',36,'in')
    for tab,pattern,chosen,topics in [
        (deck,'*Diaphragm*Manual*xlsx',D,[(4,'nominal strength','plf'),(5,'shear stiffness','kip/in')]),
        (chord,'*Chord*Schedule*xlsx',B,[(3,'allowable tension','kip'),(4,'allowable compression','kip')])]:
        for row in sorted(set(chosen.values())):
            for col,topic,unit in topics:
                cite(code(pattern),tab.worksheets[0].title,topic,row[col],unit,row[0])
    # Use drawing notes alongside the written criteria. In particular the shop
    # elevations describe fabrication openings, not the subsequent field work.
    for pattern,noteset in [
        ('A-101*Roof*Plan*.dxf',[(1,'as-built footprint','include generator notch'),(2,'opening geometry','federated model')]),
        ('A-301*Elevations*.dxf',[(1,'openings','fabrication only'),(2,'typical parapet','31 ft')]),
        ('PC-S02*Elevations*.dxf',[(3,'screen exception','use scan'),(4,'field cuts','verify current model'),(5,'joint shear','none')]),
        ('*Roof_Framing_Plan*.dxf',[(1,'rib direction','east-west'),(2,'joist spacing','5 ft'),(3,'girder spacing','40 ft'),
            (4,'deck selection','one type per zone'),(5,'chord layout','perimeter'),(6,'drag struts','generator yard'),
            (7,'opening collectors','mechanical well'),(8,'notched zone','clip to boundary')])]:
        annotations=[v.dxf.text for v in ezdxf.readfile(src(pattern)).modelspace().query('TEXT')]
        for ix,topic,value in noteset:
            if any(re.match(rf'^(?:NOTE )?{ix}[.:]',v,re.I) for v in annotations):
                cite(code(pattern),'Note '+str(ix),topic,value,'drawing')
    if rr['Register'].max_row<151:
        cite(src('*.ifc').stem,'Pset_OpeningCommon','field cuts',', '.join(changes),'panel mark')
    assert rr['Register'].max_row<=151
    governing={w:sc[int(np.argmax(abs(v)))][0] for w,v in r['wall'].items()}
    note='# Lateral design review | ASD\n\n| item | value | source |\n|---|---|---|\n'
    for a,b,d in [('Kzt',Kzt,code('*Topographic*pdf')),('Ke',round(Ke,7),code('*Site_Survey*pdf')),('q_h_psf',round(q,4),design),
        ('screen_wall_top_ft',screen,code('*Scan_Report*pdf')),('asbuilt_opening_panel',', '.join(changes),'IFC openings'),
        ('asd_combination',f'{wind_factor:g}W',design),('omega_d',omega,code('*Diaphragm*Manual*xlsx')),('analysis_method','DIAPH-MT 1.0 semi-rigid membrane',design),('mesh_level','L2',design)]:
        note+=f'| {a} | {b} | {d} |\n'
    note+='\n| line | governing scenario |\n|---|---|\n'+''.join(f'| {w} | {v} |\n' for w,v in governing.items())
    note+=f"""
The earlier preliminary topographic assumption is superseded by the final terrain study at all elevations. The current AHJ letter sets Category {risk} and {V:g} mph. The topographic study gives Kzt = {Kzt:g}. Use the site study and the surveyed benchmark at {zg} ft, not a sea-level assumption. Exposure {exposure} applies. The internal pressure cancels across the enclosed building. Use the project wind study, excluding the archived lateral study of another building.

The IFC and scan supersede the original precast schedule. The north screen rises to {screen:g} ft instead of the typical parapet. Field changes at {', '.join(changes)} alter stiffness. Pressure covers the gross facade while active legs exclude openings. Above-deck load is multiplied by its centroid height over deck height. Each leg contributes an independent spring. Deck strips in {special} use the span adjustment {adjust} on stiffness only.

The bilinear membrane includes axial collectors and full length chords. Patch reactions are summed per wall, divided by its length, then applied with consistent nodal weights. The panel stability sensitivity check across all three mesh levels adds {extra_ties} tie assemblies for demands near gross resistance, within the budget. Embed layouts include both ends of each panel to limit spacing. Torsional couples use tributary area about the plan centroid. The intermediate mesh governs reporting. Reaction change on W is {conv:.3%}. Relative displacement peaks at {r['drift'].max():.5f} in. Pier motion peaks at {r['pier_motion']:.5f} in. Installed cost is USD {rank[-1]:,.2f} against USD {cap:,.2f}. This is a simulated design for independent review, not an authorization to build.
"""
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        wb.save(folder/'lateral_schedule.xlsx');rr.save(folder/'constraint_register.xlsx')
        (folder/'design_basis.md').write_text(note)
        doc=ezdxf.readfile(src('diaphragm_plan*emplate.dxf'));space=doc.modelspace()
        for view,az,offset in [('TRANSVERSE',0,0),('LONGITUDINAL',90,W+80)]:
            i=next(i for i,row in enumerate(sc) if int(row[1])==az)
            def point(p):return (float(p[0]+offset),float(p[1]))
            def label(p,msg,size=1.8):
                space.add_text(msg,height=size,dxfattribs={'layer':'S-ANNO-TEXT'}).set_placement(point(p))
            def segment(p,q,layer):space.add_line(point(p),point(q),dxfattribs={'layer':layer})
            label((0,H+26),f'{view}   {sc[i][0]}   ASD   {wind_factor:g}W   |   SHEAR plf   REACTION kip',3.0)
            for p,q0 in grids:segment(p,q0,'S-GRID')
            for poly in shapes:space.add_lwpolyline(list(map(point,poly)),close=True,dxfattribs={'layer':'S-DIAP-ZONE'})
            for z,d in D.items():label(zones[z].min(axis=0)+[4,10],z+' '+d[0])
            for b,(p,q0) in bars.items():
                segment(p,q0,'S-CHRD' if b.startswith('C-') else 'S-COLL')
                label((p+q0)/2+[2,2],b+' '+B[b][0],1.25)
            for w,(p,q0) in walls.items():
                unit=(q0-p)/np.linalg.norm(q0-p);normal=unit[::-1]*(1 if w[0] in 'SW' else -1)
                mid=(p+q0)/2;tip=mid-normal*12
                segment(mid,tip,'S-WALL-REAC');label(tip,w+f' {abs(r["wall"][w][i]):.2f} kip')
                for f in [.25,.5,.75]:
                    a=p+f*(q0-p);v=r['samples'][w,f][i]
                    segment(a,a+normal*(2+v/40),'S-DIAP-SHEAR');label(a+normal*6,f'{v:.0f}',1.4)
        doc.saveas(folder/'diaphragm_plan.dxf')
        out=pymupdf.open()
        def page(title,content):
            sheet=out.new_page(width=612,height=792)
            sheet.insert_text((42,50),title,fontsize=16)
            sheet.insert_text((42,73),f'ASD   /   {wind_factor:g}W     |     DIAPH-MT    /    review copy',fontsize=10)
            for j,line in enumerate(content):sheet.insert_text((42,102+14*j),line[:102],fontsize=8.5,fontname='cour')
        page('Wind pressures and parapet cantilever transfer',[
          f'V {V:g} mph   Kzt {Kzt:g}   Kd {Kd:g}   Ke {Ke:.6f}    qh {q:.3f} psf    deck {h:g} ft',
          'Gross patch reaction per foot = pressure x (upper^2 - lower^2) / (2 x deck height).',
          'Use Cp at mean roof and net GCpn at panel top. No additional internal term.',
          f'Screen {screen:g} ft: velocity pressure {pressure(screen):.3f} psf. Pressure above deck has increased leverage.',
          'Connections: check gross panel stability, leg stiffness, embed spacing and shear at panel level.',
          f'Base shear per ft {base:g} kip. Embed resistance {embed:g} kip. Tie resistance {tie:g} kip.',
          f'Maximum connection utilization {connections(r)[1]:.4f}. Installed scope USD {rank[-1]:,.2f}.',
          'Design basis: IFC and current survey control. Enclosed, exposure C. Torsional cases include plan couple.',
          'Mesh      elements      peak plf      W reaction kip']+
          [f'L{i+1} {l["elements"]:14} {l["shear"]:14.2f} {abs(l["wall"]["W"][0]):16.3f}' for i,l in enumerate(levels)])
        for i,(sid,*_) in enumerate(sc):
            page('Diaphragm reactions and shears   /   '+sid,['Shear wall loads and reactions     line plf       reaction kip       quarter station shears plf']+
                [f'{w:9} {abs(sum((b-a)*v[i] for a,b,v in loads[w]))*1000/np.linalg.norm(walls[w][1]-walls[w][0]):25.2f} {abs(r["wall"][w][i]):16.2f}   '+''.join(f'{r["samples"][w,f][i]:10.1f}' for f in [.25,.5,.75]) for w in walls]+
                ['','Chord forces and collectors       section     axial kip     allowable kip']+
                [f'{b:15} {v[0]:>21} {r["forces"][b][i]:13.3f} {min(v[3:5]):15.2f}' for b,v in B.items()]+
                ['',f'Relative movement in: X {r["drift"][0,i]:.4f}    Y {r["drift"][1,i]:.4f}','Zone     deck type       all-case envelope plf      ASD capacity plf']+
                [f'{z:8} {v[0]:15} {r["zones"][z][1]:15.2f} {v[4]/omega:19.2f}' for z,v in D.items()])
        out.save(folder/'calculations.pdf',deflate=True);out.close()
        assert len(ezdxf.readfile(folder/'diaphragm_plan.dxf').modelspace())>0
        with pymupdf.open(folder/'calculations.pdf') as p:assert len(p)==1+len(sc)
        for path in folder.glob('*.xlsx'):assert all(s.max_row>1 for s in openpyxl.load_workbook(path))
        items={path.name:path.read_bytes() for path in folder.iterdir()}
        write_package(dest,items,{'lateral_schedule.xlsx','constraint_register.xlsx','diaphragm_plan.dxf','calculations.pdf','design_basis.md'})
    print(json.dumps(dict(files=list(items),cost=rank[-1],wall_change=float(conv),connection_ratio=float(connections(r)[1]),relative_in=float(r['drift'].max()),panels=len(panels),scenarios=len(sc))))
