# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Constrained rectilinear corridor search and conductor selection from field tables."""
def civil(root):
    zones=defaultdict(list)
    points={}
    tagged=[]
    walls=[]
    for f in sorted(root.glob('*/*.dxf')):
        drawing=ezdxf.readfile(f).modelspace()
        labels=[(e.dxf.text,Point(*tuple(e.dxf.insert)[:2])) for e in drawing if e.dxftype()=='TEXT']
        for e in drawing:
            lay=e.dxf.layer
            if e.dxftype()=='LWPOLYLINE' and lay in ('BLDG','PAVEMENT','AREA-CONGESTED','AREA-CRANE','CHANNEL','KEEPOUT'):
                poly=Polygon(e.get_points('xy'))
                if lay=='PAVEMENT' and any('DO NOT OPEN' in t and poly.covers(p) for t,p in labels):zones['NO-CUT'].append(poly)
                if lay=='CHANNEL' and not e.closed:continue
                zones[lay].append(poly)
            if e.dxftype()=='LINE' and lay=='RAIL':
                zones[lay].append(LineString([tuple(e.dxf.start)[:2],tuple(e.dxf.end)[:2]]).buffer(12,cap_style=2))
            if lay in ('TERMINALS','EQUIP','FUELING'):
                if e.dxftype()=='POINT':p=Point(*tuple(e.dxf.location)[:2])
                elif e.dxftype()=='CIRCLE' and lay=='EQUIP':p=Point(*tuple(e.dxf.center)[:2])
                elif e.dxftype()=='LINE':
                    a,b=tuple(e.dxf.start)[:2],tuple(e.dxf.end)[:2]
                    p=LineString([a,b]).interpolate(.5,normalized=True)
                else:continue
                if lay=='FUELING':zones[lay].append(p);continue
                text=min((x for x in labels if any(w in x[0] for w in ['ENTRY ZONE','STUB-OUT','PAD-MOUNTED','CONNECTION POINT'])),key=lambda x:x[1].distance(p))[0]
                if 'ENTRY' in text:walls.append((text,(p.x,p.y),a[0]==b[0]))
                elif 'STUB-OUT' in text:
                    bounds=min(zones['BLDG'],key=lambda b:b.distance(p)).bounds
                    points[text.split()[0]]=(p.x,p.y)
                    points[text.split()[0]+'-direction']=p.x in bounds[::2]
                else:points[text.split()[0]]=(p.x,p.y)
    for r in csv.DictReader(locate(root,'*Tree*csv').open()):
        if r['status'].lower()=='retain':zones['TREE'].append(Point(float(r['x_ft']),float(r['y_ft'])).buffer(float(r['dbh_in'])+4))
    utilities=defaultdict(list)
    levels=defaultdict(list)
    for r in csv.DictReader(locate(root,'*Utility*csv').open()):
        top=float(r['top_of_pipe_depth_in'])
        levels[r['utility_id']].append((top,top+float(r['outside_diameter_in'])))
        utilities[r['utility_id']].append((float(r['x_ft']),float(r['y_ft'])))
    for pts in utilities.values():zones['PIPE'].append(LineString(pts))
    z={k:unary_union(v) for k,v in zones.items()}
    z['profiles']=[(LineString(pts),min(t for t,b in levels[key]),max(b for t,b in levels[key])) for key,pts in utilities.items()]
    return points,walls,z

def crossing_cover(path,z,height):
    cover=36
    for _,top,bottom in sorted((item for item in z['profiles'] if path.intersects(item[0])),key=lambda x:x[1]):
        if top<cover+height+12:
            cover=max(cover,math.ceil(bottom+12))
    return cover

def terminal(key,desc,pts,walls):
    if key in pts:return pts[key],None
    if key.split('-')[-1] in pts:return pts[key.split('-')[-1]],pts.get(key.split('-')[-1]+'-direction')
    axis={'N':'NORTH','S':'SOUTH','E':'EAST','W':'WEST'}.get(key.split('-')[-1])
    for text,p,vertical in walls:
        if axis and axis in text or not axis and text.split()[0] in desc:return p,vertical
    raise ValueError('Unmapped terminal '+key)

def align(a,b,start,end,z,inside,previous):
    x,y=a
    u,v=b
    blocked=z['KEEPOUT'].buffer(.1) if inside else unary_union([z['BLDG'].buffer(3),z['TREE']])
    penalties=[] if inside else [(z['PAVEMENT'],.4),(z['NO-CUT'],2),(z['RAIL'],3),(z['PIPE'].buffer(7),6)]
    choices=[]
    for axis in [0,1]:
        lo,hi=sorted((a[axis],b[axis]))
        for mid in {lo,hi,(lo+hi)/2,*range(int(lo)-60,int(hi)+61,20)}:
            pts=[a,(mid,y),(mid,v),b] if axis==0 else [a,(x,mid),(u,mid),b]
            pts=[k for k,_ in itertools.groupby(pts)]
            if start is not None and (pts[0][1]==pts[1][1])!=start:continue
            if end is not None and (pts[-1][1]==pts[-2][1])!=end:continue
            line=LineString(pts)
            cost=line.length+len(pts)*44+line.intersection(blocked).length*1000
            cost+=sum(f*line.intersection(g).length for g,f in penalties)
            cost+=sum(1000 for s,t in zip(pts,pts[1:]) if math.dist(s,t)<(4 if inside else 26))
            cost+=sum(20*line.intersection(other.buffer(20)).length for other in previous)
            choices.append((cost,pts))
    if not inside:
        for dx in [60,120,200]:
            for sign in [1,-1]:
                for dy in [-100,-80,-60,60,80,100]:
                    pts=[a,(x+dx*sign,y),(x+dx*sign,v+dy),(u,v+dy),b] if start else [a,(x,y+dx*sign),(u+dy,y+dx*sign),(u+dy,v),b]
                    if end is not None and end==start:continue
                    l=LineString(pts)
                    if not l.is_simple or min(math.dist(s,t) for s,t in zip(pts,pts[1:]))<26:continue
                    choices.append((l.length+220+l.intersection(blocked).length*1000+sum(f*l.intersection(g).length for g,f in penalties)+sum(20*l.intersection(other.buffer(20)).length for other in previous),pts))
    if not choices:
        for d,e in itertools.product([40,80,-40,-80],repeat=2):
            pts=[a,(x+d,y),(x+d,v+e),(u,v+e),b] if start else [a,(x,y+d),(u+e,y+d),(u+e,v),b]
            l=LineString(pts)
            choices.append((l.length+1000*l.intersection(blocked).length+sum(f*l.intersection(g).length for g,f in penalties),pts))
    def tangents(option):
        cost,pts=option
        if inside:return cost
        l=LineString(pts)
        for a,b,m in splits(l,z,False):
            legs=list(substring(l,a,b).coords)
            if m!='CE' and len(legs)>2:cost+=5000
            for i,(p,q) in enumerate(zip(legs,legs[1:])):
                if math.dist(p,q)<25*((i>0)+(i<len(legs)-2)):cost+=5000
        return cost
    return LineString(min(choices,key=tangents)[1])

def splits(line,z,inside):
    if inside:return [(0,line.length,'RMC')]
    ranges=[]
    for shape,method in [(z['NO-CUT'].buffer(8),'HDD'),(z['CHANNEL'].buffer(28),'HDD'),(z['RAIL'],'JB')]:
        common=line.intersection(shape)
        for g in getattr(common,'geoms',[common]):
            if g.length<.01:continue
            a,b=sorted(line.project(Point(p)) for p in (g.coords[0],g.coords[-1]))
            ranges.append((a,b,'JS' if method=='JB' and b-a>50 else method))
    prev=0
    result=[]
    for a,b,m in sorted(ranges):
        if b<=prev:continue
        if a>prev:result.append((prev,a,'CE'))
        result.append((max(a,prev),b,m))
        prev=b
    if prev<line.length:result.append((prev,line.length,'CE'))
    return result

def tables(root):
    amp=book(root,'*Ampacity*.xlsx')
    def values(name):return [r for r in list(amp[name].values)[5:] if r[0]!=None]
    td=readpdf(root,'*Cable_Data*.pdf')
    dims={k:(float(d),float(w)) for k,d,w in re.findall(r'([\d/]+) (?:AWG|kcmil)\n[\d.]+\n[\d,]+\n([\d.]+)\n([\d.]+)',td.split('4.1 ')[0])}
    fault={r[0]:list(map(float,r[1:])) for r in re.findall(r'([\d/]+) (?:AWG|kcmil)\n([\d.]+)\n([\d.]+)\n([\d.]+)\n([\d.]+)',td.split('4.10 ')[-1])}
    ambient={str(r[0]):r[2] for r in values('Earth_Ambient_Correction')}
    depth={str(r[0]):r for r in values('Depth_Correction_Ductbank')}
    soil=[(r[1],r[2],max(r[5],r[9])) for r in list(book(root,'Thermal*.xlsx')['Field_Tests'].values)[5:] if r[0]]
    tests={}
    for f in root.rglob('B-*.csv'):
        raw=list(csv.reader(f.open()))
        info={r[0]:r[1] for r in raw if len(r)==2}
        if 'x_ft' not in info:continue
        gw=info['groundwater_depth_ft']
        tests[float(info['x_ft']),float(info['y_ft'])]=(float(gw) if gw[0].isdigit() else 999,[r for r in raw if len(r)>4 and r[0][:1].isdigit()])
    def ground(p,dep):
        water,layers=tests[min(tests,key=lambda a:math.dist(a,p))]
        unstable=any(float(r[0])<dep and r[2][:1] in 'SG' for r in layers)
        return ('C' if unstable or water<dep else 'B'),water<dep
    settings={r[0]:r for r in book(root,'Protective*.xlsx')['Settings'].values if isinstance(r[6],(int,float))}
    ducts=values('Ductbank')
    air=values('Air')
    def cable(feeder,line,inside,mode,cover=48):
        idx=next(i for i,v in enumerate([30,48,72,120,180],1) if v>=cover)
        r=settings[feeder]
        current=r[6]
        factor=100 if 'mission' in str(r[3]).lower() or ('lineup' in str(r[3]).lower()) else 75
        rho=max(min(soil,key=lambda a:math.dist(a[:2],tuple(line.interpolate(i).coords[0])))[2] for i in range(0,math.ceil(line.length)+1,20))
        j=next(i for i,s in enumerate([.1,.25,.5,1]) if s>=r[13])
        options=[]
        for k,(d,w) in dims.items():
            if fault[k][j]<r[12]:continue
            for n in range(1,5):
                if inside:cap=next(a[3] for a in air if str(a[0])==k and a[1]=='conduit in air' and a[2]==40)
                else:cap=min(a[6] for a in ducts if str(a[0])==k and a[1]==n and a[2]==min(t for t in [60,90,120,150] if t>=rho) and a[3]==factor)*ambient[k]*depth[k][idx]
                if cap*n<current:continue
                for trade,diam in [(5,5.047 if inside else 5.263),(6,6.065 if inside else 6.265)]:
                    if 3*(d/diam)**2>.4 or 2.8<=diam/d<=3.2:continue
                    if not inside and (3*(d/5.42)**2>.4 or 2.8<=5.42/d<=3.2):continue
                    score=n*(12+8*w+trade*2)-(cap*n-current)*(.04 if mode=='RESERVE' else 0)
                    options.append((score,k,n,trade,cap,d,w,current,diam))
        return min(options)[1:]
    return cable,ground,settings

def circuits(root,rfp,mode):
    points,walls,z=civil(root)
    select,ground,settings=tables(root)
    prev=defaultdict(list)
    for k,x,y,f,desc in re.findall(r'\n([A-Z]\d+)\n([\w-]+)\n([\w-]+)\n([\w-]+)\n([^\n]+)',rfp.split('1.3 Terminals')[0]):
        a,start=terminal(x,desc,points,walls)
        b,end=terminal(y,desc,points,walls)
        inside='inside' in desc.lower()
        bus=settings[f][1].split('bus ')[-1] if 'bus ' in settings[f][1] else ''
        line=align(a,b,start,end,z,inside,[g for h in prev if h!=bus for g in prev[h]] if bus else [])
        if bus:prev[bus].append(line)
        sections=splits(line,z,inside)
        cover=48
        while True:
            cab=select(f,line,inside,mode,cover)
            ducts=cab[1]+math.ceil(cab[1]/2)
            rows=2 if ducts>=4 and ducts%2==0 else 1
            height=rows*((5.563 if cab[2]==5 else 6.625)+3)+3
            needed=max([48]+[crossing_cover(substring(line,a,b),z,height) for a,b,m in sections if m=='CE'])
            if needed<=cover:break
            cover=needed
        yield k,f,line,inside,sections,cab,ground,z
