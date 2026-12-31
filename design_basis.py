# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Read coordinated runs, electrical design memoranda and manufacturer tables."""
import re,math,itertools,collections,functools,io,zipfile
import openpyxl,pymupdf,ezdxf,numpy as np
from pathlib import Path
def single(base,mask):
    paths=[p for p in base.rglob(mask) if not re.search('superseded|obsolete|archive',str(p.relative_to(base)),re.I)]
    def key(p):
        rev=re.search(r'Rev([A-Z]|\d+)\b',p.stem,re.I)
        return (int(rev[1]) if rev and rev[1].isdigit() else ord(rev[1].upper()) if rev else 0,p.name)
    return max(paths,key=key)
def extract(base,mask):
    p=single(base,mask)
    if p.suffix=='.docx':return '\n'.join(r.text for r in Document(p).paragraphs)
    with pymupdf.open(p) as doc:return '\n'.join(x.get_text() for x in doc)
def table(base,mask,tab=0):
    w=openpyxl.load_workbook(single(base,mask),read_only=True,data_only=True)
    data=list(w.worksheets[tab].values if isinstance(tab,int) else w[tab].values)
    w.close()
    return [r for r in data[1:] if r[0]!=None]
def floats(rx,s):
    return tuple(map(float,re.search(rx,' '.join(s.split()),re.I).groups()))
def coordination(base):
    model=single(base,'*.ifc').read_text(errors='replace')
    rows={k:t for k,t in re.findall(r'^#(\d+)=\s*(.*);',model,re.M)}
    def refs(k):return re.findall(r'#(\d+)',rows[k])
    def point(k):return np.array(list(map(float,re.search(r'\(\((.*?)\)\)',rows[k])[1].split(','))))/304.8
    def origin(k):
        if not k:return np.zeros(3)
        a=refs(k)
        return point(refs(a[-1])[0])+(origin(a[0]) if len(a)>1 else 0)
    rooms={};lamps=collections.defaultdict(list)
    sets=collections.defaultdict(collections.Counter);bores={}
    for k,s in rows.items():
        if not s.startswith(('IFCSPACE(','IFCLIGHTFIXTURE(','IFCCABLECARRIERSEGMENT(')):continue
        txt=re.findall("'([^']*)'",s)
        name=txt[1]
        loc,rep=refs(k)[-2:]
        body=refs(refs(rep)[0])[-1]
        if s.startswith('IFCSPACE'):
            profile=rows[refs(body)[0]]
            dims=[float(x)/304.8 for x in (profile[:-1].split(',')[-2:]+[rows[body][:-1].split(',')[-1]])]
            rooms[name]=(origin(loc),np.round(dims,6),txt[-1])
        elif s.startswith('IFCLIGHT'):
            if name.startswith('LTG-'):lamps[name.split('-')[1]].append((txt[-1],origin(loc)))
        else:
            m=re.fullmatch(r'CND-(.*?)-(\d+)-(\d+)',name)
            if not m or re.search(r'-REV',name):continue
            pts=[point(x) for x in refs(body)]
            sets[m[1]][m[2]]+=sum(math.dist(a,b) for a,b in zip(pts,pts[1:]))
            bores[m[1]]=float(txt[-1].split('in')[0])
    return rooms,lamps,{k:(max(v.values()),len(v),bores[k]) for k,v in sets.items()}
def steps(base,out):
    loads=table(base,'M-*_Mechanical*.xlsx','Generator transfer loads')
    loads=[(*r[:4],float(r[4]),float(r[5])) for r in loads]
    gen=extract(base,'*Engine-Generator*pdf')
    kw,kva=floats(r'Rating, standby ([\d.]+) kW / ([\d.]+) kVA',gen)
    react,=floats(r'([\d.]+) per unit on the',gen)
    study=extract(base,'GSB*pdf')
    delay,slope=floats(r'seconds\) = ([\d.]+) \+ ([\d.]+)',study)
    dip_limit,seconds=floats(r'dip must not exceed (\d+) percent.*?within (\d+) seconds',out.std)
    mandatory={x[2] for x in loads if '700' in str(x[3])}
    lag,=floats(r'optional standby switch transfers (\d+) seconds',out.std)
    out.lag=lag
    tags=range(len(loads))
    if sum(r[4] for r in loads)>kva:raise ValueError('standby capacity')
    @functools.lru_cache(None)
    def best(mask):
        if not mask:return ()
        carried=sum(loads[i][4] for i in tags if not mask>>i&1)
        part=mask;answer=None
        while part:
            group=[loads[i] for i in tags if part>>i&1]
            start=sum(x[5] for x in group)
            dip=100*react*start/(kva+react*(start+carried))
            t=delay+slope*dip
            if dip<=dip_limit and t<=seconds and (carried or all((r in group)==(r[2] in mandatory) for r in loads) or (not lag and all(r in group for r in loads if r[2] in mandatory))):
                tail=best(mask^part)
                if tail is not None:
                    opt=((', '.join(r[0] for r in group),start,dip,t,carried),)+tail
                    if answer is None or (len(opt),max(x[2] for x in opt))<(len(answer),max(x[2] for x in answer)):answer=opt
            part=(part-1)&mask
        return answer
    schedule=best(2**len(loads)-1)
    out.data['StepLoad']=[[i,*r] for i,r in enumerate(schedule,1)]
    out.gen=(kw,kva,dip_limit,seconds)
    return mandatory
def circuits(base,out,runs,emergency):
    conductors=[(m[0],*map(float,m[1:])) for m in re.findall(r'(?m)^(\d+(?:/0)?)\s+(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+)\s+(\d+)\s*$',extract(base,'CDS*pdf'))]
    ducts={float(t):[float(x or 0) for x in a] for t,*a in re.findall(r'(?m)^([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)$',extract(base,'RDS*pdf').replace('not made','0'))}
    fdb=extract(base,'FDB*pdf').replace('metallic\ntubing','metallic tubing').replace('transformer\nsecondary','transformer secondary')
    pf,=floats(r'power factor is ([\d.]+)',fdb)
    lines=re.findall(r'(?m)^([A-Z][\w-]*)\n([^\n]+)\n([A-Z][\w-]*)\n(\d+)\n(\d+)\n(electrical metallic tubing|rigid metal conduit|PVC)',fdb)
    limit,normal,critical=floats(r'must not exceed (\d+) percent of the interior.*?without change: (\d+) percent.*?emergency system to (\d+) percent',out.std)
    imped={};parents={};volts={}
    for tag,src,dst,v,i,material in lines:
        v,i=int(v),float(i)
        length,count,model=runs[tag]
        col=['electrical metallic tubing','rigid metal conduit','PVC'].index(material)
        if src in emergency:emergency.add(dst)
        vmax=critical if dst in emergency else normal
        options=[]
        for bore,areas in sorted(ducts.items()):
            if bore<model or not areas[col]:continue
            for n in range(1,count+1):
                for j,(size,r,x,area,amp,_) in enumerate(conductors):
                    if amp*n<i or (n>1 and '/' not in size and int(size)<250):continue
                    g=j-int('/' not in size and int(size)>=250)
                    fill=100*(4*area+conductors[g][3])/areas[col]
                    vd=math.sqrt(3)*i*(r*pf+x*math.sqrt(1-pf*pf))*length/10/n/v
                    if fill<=limit and vd<=vmax:
                        options.append((area*n,n,size,vd,fill,complex(r,x)*length/(1000*n)))
            if options:break
        _,n,size,vd,fill,z=min(options)
        out.data['Feeders'].append([tag,length,n,size,bore,vd,fill,i,vmax,n*next(row[4] for row in conductors if row[0]==size)])
        if bore!=model:out.find(single(base,'*.ifc').name,'Feeder '+tag,f'Raceway fill exceeds {limit:g}% for {model:g} in model conduit at required ampacity',f'Increase raceway trade size to {bore:g} in, {n} set(s) of {size}')
        if 'GEN' in src:continue
        parents[dst]=src;imped[dst]=z;volts[dst]=v
    out.find(single(base,'*One-Line*Rev*.dxf').stem,'General note 3','Conductors from the 35% selection predate routed lengths','Use recalculated feeder schedule, voltage drop and fill in Feeders.')
    out.find(single(base,'*.ifc').name,'Raceway revision','Superseded raceway runs overlap current routes','Use current segments only and count parallel routes once for length.')
    study=extract(base,'SCB*pdf')
    xf={t:tuple(map(float,nums)) for t,*nums in re.findall(r'(?m)^(T-[\w-]+)\n([\d.]+)\n([\d.]+)\n([\d.]+)$',study)}
    util=extract(base,'UP*Rev*.pdf')
    mva,xr,kva,v,zp,txr=floats(r'([\d.]+) MVA, X/R = ([\d.]+).*?(\d+) kVA, (\d+)Y.*?Z = ([\d.]+) %, X/R = ([\d.]+)',util)
    def zrx(value,ratio):return value*complex(1,ratio)/math.hypot(1,ratio)
    upstream=zrx(v*v/(mva*1e6),xr)+zrx(v*v*zp/(kva*1e5),txr)
    motors=collections.Counter()
    for e in ezdxf.readfile(single(base,'*One-Line*Rev*.dxf')).modelspace():
        if e.dxftype() not in ('TEXT','MTEXT'):continue
        text=e.dxf.text
        if text.split() and text.split()[0] in parents:bus=text.split()[0]
        label=re.search(r'^(\d+)Y/\d+V (\d)PH (\d)W\s+(\d+)A BUS',text)
        if label:out.buses[bus]=tuple(map(int,label.groups()))
        m=re.search(r'TOTAL FLA ([\d.]+)',text)
        if m:
            b=bus
            while b in parents:
                motors[b]+=float(m[1])
                b=parents[b]
    fault={}
    rates={int(a):list(map(int,re.findall(r'\d+',b))) for a,b in re.findall(r'(\d+) V equipment ([\d, ]+)',study)}
    factor,=floats(r'Add (\d+) times',study)
    for bus,src in parents.items():
        u=volts[bus]
        total=fault.get(src,upstream)*(u/volts.get(src,v))**2+imped[bus]
        if src in xf:
            cap,pct,ratio=xf[src]
            total+=zrx(u*u*pct/(cap*1e5),ratio)
        fault[bus]=total
        if bus in xf:continue
        ka=(u/math.sqrt(3)/abs(total)+factor*motors[bus])/1000
        rating=min(a for a in rates[u] if a>=ka)
        out.data['ShortCircuit'].append([bus,u,ka,rating])
    out.find(single(base,'SCB*pdf').stem,'Table 2','Earlier service transformer data superseded',f'Recomputed with {kva:g} kVA, {zp:g}% and {mva:g} MVA utility source per '+single(base,'UP*Rev*.pdf').stem)
