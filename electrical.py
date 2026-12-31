# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Read an issued radial network for simulated coordination. No field use."""
import csv,re,json,io,sys,math,itertools,tempfile
from pathlib import Path
from collections import defaultdict,Counter
from types import SimpleNamespace as Row
import openpyxl,ezdxf,pymupdf,numpy as np
from scipy.optimize import milp,LinearConstraint,Bounds
from scipy.sparse import csc_matrix

def distribution(root):
    docs={};sheets={};routes={};rise={};notes=[];books={};nums={}
    for p in sorted(root.rglob('*')):
        if not p.is_file() or any(t.is_symlink() or t.name.startswith('.') for t in (p,*p.parents)) or 'SUPERSEDED' in p.name.upper():continue
        ext=p.suffix.lower()
        if ext=='.pdf':
            with pymupdf.open(p) as d:
                docs[p.stem]='\n'.join(pg.get_text() for pg in d)
        if ext=='.xlsx':
            for w in openpyxl.load_workbook(p,data_only=True):books[w.title]=list(w.values)
        if ext=='.dxf':
            text=[]
            for e in ezdxf.readfile(p).modelspace():
                if e.dxftype() in ('TEXT','MTEXT'):
                    s=' '.join(e.dxf.text.split())
                    text.append(s)
                    m=re.match(r"(\S+) RISE ([\d.]+)'",s)
                    if m:rise[m[1]]=float(m[2])
                if e.dxftype()=='LWPOLYLINE' and e.dxf.layer.startswith('E-RTE-'):
                    key=e.dxf.layer[6:]
                    points=list(e.get_points('xy'))
                    routes[key]=routes.get(key,0)+sum(math.dist(u,v) for u,v in zip(points,points[1:]))
            sheets[p.stem.split('_')[0]]=text
            notes.extend(text)
        if ext=='.csv':
            with p.open(encoding='utf-8-sig') as f:
                rows=list(csv.reader(f))
            if 'DLY-TAVG-NORMAL' in rows[0]:
                a,b=[rows[0].index(x) for x in ('DLY-TAVG-NORMAL','DLY-TMAX-NORMAL')]
                temps=[(float(r[a]),float(r[b])) for r in rows[1:] if float(r[a])>-100]
                outdoor=math.ceil((max(t[1] for t in temps)-32)/1.8)
                earth=(np.mean([t[0] for t in temps])-32)/1.8+3
            elif any('cmil' in r for r in rows[:10]):
                start=next(i for i,r in enumerate(rows) if 'cmil' in r)
                prices={r[0]:list(map(float,r[1:])) for r in rows[start+1:] if len(r)>8}
                discount,threshold=re.search(r'deduct ([\d.]+) percent.*?reaches ([\d,]+) feet',' '.join(r[0] for r in rows[:start])).groups()
    def pdf(marker):
        return next(s for s in docs.values() if marker in s)
    spec=pdf('Mutual heating')
    catalog=pdf('Reference raceway trade size')
    owner=re.search(r'EDS-\d+ Rev \d+',spec)[0]
    num=lambda pat,text:float(re.search(pat,text,re.I)[1])
    geo=pdf('Thermal backfill')
    soil=num(r'([\d.]+) K.m/W at and below',geo)
    concrete=num(r'([\d.]+) K.m/W at the specified mix',geo)
    sun=num(r'S = (\d+) W/m2',spec)
    end=num(r'termination allowance of (\d+) feet',spec)
    roof=outdoor+num(r'roof, add (\d+) K',spec)
    tray=num(r'([\d.]+) inch usable width',pdf('usable width'))
    memo=pdf('ceiling cavity')
    hot=num(r'(\d+) degrees C row',memo)
    ceiling=num(r'(\d+)\s+branch and feeder raceways',memo)
    code=' '.join(notes)
    nfpa=int(num(r'\(NEC\), (\d{4})',code));ibc=int(num(r'\(IBC\), (\d{4})',code))
    adopter=re.search(r'(UFC [\d-]+) DOD BUILDING CODE',code)[1]
    project=re.search(r'PROJECT (\S+) ISSUED',code)[1]
    sizes=list(prices)
    table={}
    for mat,block in zip(('CU','AL'),[catalog.split('4.2 Copper')[1].split('4.3 Aluminium')[0],catalog.split('4.3 Aluminium')[1].split('4.4 Reference')[0]]):
        lines=block.splitlines()
        for i,k in enumerate(lines):
            if k in prices and i+11<len(lines) and lines[i+1].isdigit() and int(lines[i+1])>1000:
                table[mat,k]=list(map(float,lines[i+1:i+12]))
    assert len(table)>=len(sizes)*2
    ref=catalog.split('4.4 Reference')[1].split('4.5 Ambient')[0].splitlines()
    trade={s:float(ref[ref.index(s)+1]) for s in sizes}
    ids=[float(s) for s in catalog.split('4.6.1 Rigid')[1].split('4.7 Construction')[0].splitlines() if re.fullmatch(r'[0-9.]+',s)]
    diameter=dict(zip(ids[::3],ids[1::3]))
    conduit={float(re.search(r'([\d.]+) inch',r[0])[1]):r[2:4] for r in books['Unit prices'][1:] if 'inch trade' in r[0]}
    banks={}
    for text in sheets.values():
        for part in ' '.join(text).split('SECTION - DUCT BANK ')[1:]:
            name=part.split()[0]
            width,height=map(float,re.search(r'ENCASEMENT ([\d.]+) IN WIDE x ([\d.]+) IN DEEP',part).groups())
            inside,outside=map(float,re.search(r'EPC-40: ([\d.]+) IN INSIDE, ([\d.]+) IN OUTSIDE',part).groups())
            cover=num(r'COVER TO TOP OF ENCASEMENT (\d+)',part)
            positions={k:(float(x),float(y)) for k,x,y in re.findall(r'(\w+) X ([\d.]+) DEPTH ([\d.]+) AVAILABLE',part)}
            banks[name]=Row(pos=positions,L=cover+height/2,di=inside,do=outside,db=math.sqrt(4*width*height/math.pi))
    equipment={r[0]:r for r in books['Equipment'][1:]}
    motors={r[1]:r for r in books['Motors and packaged equipment'][1:]}
    circuits={}
    for k,desc,src,dst,kind,volts,phases,oc,load,pf,install,sheet,continuous in books['Connected loads'][1:]:
        first,last=equipment[src],equipment[dst]
        is_service=kind=='Service entrance'
        branch='branch circuit' in kind
        primary=kind.startswith('Transformer primary')
        feeder=is_service or kind=='Feeder' or kind.startswith('Transformer')
        fire=kind.startswith('Fire pump')
        design=last[2] if is_service else oc if branch else max(oc,1.25*load) if kind=='Feeder' else 1.25*load
        vd=oc if is_service or kind=='Feeder' else .8*oc if kind.startswith('Receptacle') else load*(1.06 if primary else 1)
        length=math.ceil(routes[k]+rise[k]+2*end)
        bank=install.split()[-1] if 'Duct bank' in install else None
        free='tray' in install
        temp=earth if bank else roof if free else hot if fire or 'motor control' in str(first[1]).lower() or 'motor control' in str(last[1]).lower() else ceiling
        circuits[k]=Row(k=k,desc=desc,src=src,dst=dst,kind=kind,v=volts,ph=phases,oc=oc,load=load,pf=pf,install=install,
            length=length,bank=bank,free=free,ambient=temp,design=design,vd=vd,feed=feeder,service=is_service,fire=fire,lock=motors[k][5] if fire else 0,
            term=min(first[4],last[4],60 if oc<=100 else 75),maxset=min(first[6],last[6],6),
            maxsize=min(sizes.index(str(first[5])),sizes.index(str(last[5]))),ccc=2 if phases==1 else 3)
    parent={r.dst:r.k for r in circuits.values()}
    for r in circuits.values():
        r.path=[r.k]
        while circuits[r.path[-1]].src in parent:
            k=parent[circuits[r.path[-1]].src]
            if k in r.path:raise ValueError('not radial')
            r.path.append(k)
    return Row(**{k:v for k,v in locals().items() if k in 'project owner nfpa ibc adopter circuits sizes prices conduit table trade diameter banks outdoor earth soil concrete sun end roof tray ceiling hot discount threshold'.split()})
