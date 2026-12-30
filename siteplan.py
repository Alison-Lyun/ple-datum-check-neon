# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Generate a service spine with modular bays, using surveyed exclusions and programme areas."""
import math,json,re,itertools,uuid,sys
from pathlib import Path
def bbox(poly,pad=0):
    x,y=zip(*poly)
    return min(x)-pad,min(y)-pad,max(x)+pad,max(y)+pad
def mid(r):return ((r[0]+r[2])/2,(r[1]+r[3])/2)
def distance(a,b):return math.hypot(*[max(a[i]-b[i+2],b[i]-a[i+2],0) for i in (0,1)])
def area(r):return (r[2]-r[0])*(r[3]-r[1])
def cross(a,b,r):
    lo,hi=0.,1.
    for i in (0,1):
        v=b[i]-a[i]
        if abs(v)<1e-8:
            if not r[i]<=a[i]<=r[i+2]:return
        else:
            s,t=sorted([(r[k]-a[i])/v for k in (i,i+2)])
            lo=max(lo,s);hi=min(hi,t)
    if hi>=lo:return lo
def solve(d,pitch):
    site=d['site'];brief=d['brief_document'];items=sorted(d['program'],key=lambda p:p.get('phase',1))
    def number(expr):
        return float(re.search(expr,brief,re.I)[1])
    back=number(r'set back not less than ([.\d]+)')
    separation=number(r'Class H-1 [^\n]*?: ([.\d]+) m')
    noise=number(r'not exceed ([.\d]+) dB')
    access=number(r'within ([.\d]+) m of a conforming access road')
    retention=number(r'([.\d]+) percent of the total impervious')/100
    height=number(r'No structure shall exceed ([.\d]+) m')
    parcel=bbox(site['parcel']);x0,y0,x1,y1=parcel
    reserved=sorted(bbox(a['polygon'],a['buffer_m']) for a in site['exclusions'])
    supply=next(a for a in site['utility_entries'] if a['kind']=='power')
    source=supply['point'];power=supply.get('id','UTILITY')
    names={a['id']:a for a in items}
    def group(typ):return [k for k,a in names.items() if a['type']==typ]
    halls=group('data_hall')
    sub,gen,cool,bar,pond=[group(t)[0] for t in ('substation','generator_yard','cooling_plant','berm','stormwater_retention')]
    def need(k):return names[k]['min_area_m2']
    levels={k:max(1,math.ceil(a.get('min_gfa_m2',0)/need(k))) for k,a in names.items()}
    z={k:min(height-.3,pitch*n) for k,n in levels.items()}
    z.update({pond:0,bar:min(height-.25,9),sub:height-.5,cool:6,gen:4})
    upper=y1-back-1
    limits=[t for t in reserved if t[2]>x0+back and t[0]<x1-back]
    def metric(rects,phase,eye):
        result=[]
        for rec in site['receptors']:
            origin=rec['point'];energy=0
            for k,obj in names.items():
                if obj.get('phase',1)>phase or not obj.get('sound_power_db'):continue
                p=mid(rects[k]);h=max(2,z[k]);dist=math.hypot(math.dist(origin,p),h-eye)
                screened=False
                for j,r in rects.items():
                    if j==k or z[j]<=0 or names[j].get('phase',1)>phase:continue
                    t=cross(origin,p,r)
                    if t is not None and eye+t*(h-eye)<z[j]-.1:screened=True;break
                if k==gen and not screened:return 999.
                energy+=10**((obj['sound_power_db']-20*math.log10(dist)-11-10*screened)/10)
            result.append(10*math.log10(energy))
        return max(result)
    winner=None
    rw=7
    for west,east in zip(limits,limits[1:]):
        if east[0]-west[2]<rw+2:continue
        for axis in range(math.ceil(west[2]+rw/2+1),math.floor(east[0]-rw/2),2):
            for clearance,service_y,mod in itertools.product([6,9,12],range(math.ceil(east[3])+40,int(upper)-30,2),[1.,1.2,1.45]):
                rects={}; end=axis-clearance
                for k in halls:
                    depth=min(upper-west[3]-rw-2,math.ceil(math.sqrt(need(k))*mod))
                    if depth<=0:break
                    breadth=math.ceil((need(k)+1)/depth)
                    rects[k]=(end-breadth,upper-depth,end,upper)
                    end-=breadth+3
                if len(rects)!=len(halls) or end<x0+back-2:continue
                col=axis+clearance
                for k,side in [(sub,-1),(cool,1)]:
                    w=math.ceil(math.sqrt(need(k)))
                    deep=math.ceil((need(k)+1)/w)
                    y=service_y+side*(rw/2+2)
                    rects[k]=(col,min(y,y+side*deep),col+w,max(y,y+side*deep))
                gw=math.ceil(math.sqrt(need(gen)));gy=service_y+access-3;right=x1-back-2
                rects[gen]=(right-gw,gy,right,gy+math.ceil((need(gen)+1)/gw))
                if any(r[3]>upper or r[1]<y0+back or r[0]<x0+back or r[2]>x1-back for r in rects.values()):continue
                if any(distance(rects[gen],r)<separation+1 for k,r in rects.items() if k!=gen):continue
                # A detached screen across the two extreme receptor sight lines.
                westEnd=rects[cool][2]+2
                by=service_y+rw/2+1
                rects[bar]=(westEnd,by,right+2,gy-1)
                if area(rects[bar])<need(bar):continue
                network=[];edges=[]
                def route(typ,pts,phase=1,u=None,v=None):
                    link='N'+str(len(network)+1)
                    network.append(dict(id=link,type='road' if u is None else 'mv_power',phase=phase,width_m=rw if u is None else 0,geom=pts))
                    if u is not None:edges.append(dict(u=u,v=v,via=link,type=typ))
                junction=(axis,service_y)
                route('road',[(axis,y0),junction])
                spur=min(x1-rw,right+2+rw)
                route('road',[junction,(spur,service_y),(spur,mid(rects[gen])[1])])
                for k in halls:
                    if axis-rects[k][2]>access:
                        branch_y=rects[k][1]-rw/2-1
                        route('road',[(axis,branch_y),(rects[k][2]-rw,branch_y)],names[k]['phase'])
                for n in network:
                    rr=bbox(n['geom'][:2],rw/2)
                    if any(distance(bbox((u,v),rw/2),r)<.1 for u,v in zip(n['geom'],n['geom'][1:]) for r in list(rects.values())+reserved):break
                else:
                    road=sum(math.dist(a,b) for n in network for a,b in zip(n['geom'],n['geom'][1:]))
                    basin=max(need(pond),retention*(sum(map(area,rects.values()))+road*rw)*1.25)
                    span=math.ceil(math.sqrt(basin))
                    rects[pond]=(x0+back,y0+back,x0+back+span,y0+back+span)
                    if any(distance(r,b)<.1 for r in rects.values() for b in reserved):continue
                    if any(distance(a,b)<.1 for a,b in itertools.combinations(rects.values(),2)):continue
                    if any(distance(rects[pond],bbox(n['geom'],rw/2))<.1 for n in network):continue
                    bus=(col-0.5,mid(rects[sub])[1])
                    # Route via the station bus and keep later phases outside earlier footprints.
                    route('utility_feed',[source,bus],names[sub]['phase'],power,sub)
                    for k in halls:
                        r=rects[k];target=(r[2]-rw,r[1]+rw);phase=names[k]['phase']
                        pts=[bus,target]
                        if any(cross(bus,target,rects[j]) is not None for j in halls if j!=k):
                            y=min(rects[j][1] for j in halls)-2
                            pts=[bus,(target[0],y),target]
                        route('power_feed',pts,phase,sub,k)
                    if any(cross(a,b,rects[k]) is not None for n in network if n['type']=='mv_power' for a,b in zip(n['geom'],n['geom'][1:]) for k in names if names[k]['phase']!=n['phase']):continue
                    levels_db=[metric(rects,i,h) for i in sorted(set(a['phase'] for a in items)) for h in (1.5,1.7)]
                    quality=max(levels_db)
                    weights=d['objective']['weights']
                    cost=sum(sum(math.dist(a,b) for a,b in zip(n['geom'],n['geom'][1:]))*weights['road_length' if n['type']=='road' else 'mv_cable_length'] for n in network)
                    rank=(max(0,quality-noise+.3),cost,quality)
                    if winner is None or rank<winner[0]:
                        winner=(rank,rects,dict(networks=network,graph=dict(nodes=list(names)+[power],edges=edges)),z,levels,names)
    if not winner:raise ValueError('No compatible shelving')
    return winner

def step(solution):
    score,rects,network,z,levels,names=solution
    records=[]
    def add(s):
        records.append('#%d=%s;'%(len(records)+1,s))
        return '#'+str(len(records))
    def quote(s):return "'"+str(s).replace("'","''")+"'"
    def guid():
        n=uuid.uuid4().int
        return quote(''.join('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$'[(n>>i)&63] for i in range(126,-1,-6)))
    def point(*a):return add('IFCCARTESIANPOINT(('+','.join(str(float(x)) for x in a)+'))')
    def agg(u,v):add(f"IFCRELAGGREGATES({guid()},$,$,$,{u},({','.join(v)}))")
    def attach(obj,key,vals):
        ps=[add(f"IFCPROPERTYSINGLEVALUE({quote(k)},$,{v},$)") for k,v in vals.items()]
        ident=add(f"IFCPROPERTYSET({guid()},$,{quote(key)},$,({','.join(ps)}))")
        add(f"IFCRELDEFINESBYPROPERTIES({guid()},$,$,$,({obj}),{ident})")
    up=add('IFCDIRECTION((0.,0.,1.))')
    east=add('IFCDIRECTION((1.,0.,0.))')
    def axis(h):return add(f'IFCAXIS2PLACEMENT3D({point(0,0,h)},{up},{east})')
    ctx=add(f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-5,{axis(0)},$)")
    units=add("IFCUNITASSIGNMENT(("+','.join(add(f'IFCSIUNIT(*,.{kind}UNIT.,$,.{unit}.)') for kind,unit in [('LENGTH','METRE'),('AREA','SQUARE_METRE'),('VOLUME','CUBIC_METRE')])+"))")
    project=add(f"IFCPROJECT({guid()},$,'Campus',$,$,$,$,({ctx}),{units})")
    site=add(f"IFCSITE({guid()},$,'Site',$,$,$,$,$,.ELEMENT.,$,$,$,$,$)")
    agg(project,[site]);buildings=[]
    for k,r in rects.items():
        a,b,c,e=r;h=float(z[k]);n=levels[k]
        vertices=[point(x,y) for x,y in [(a,b),(c,b),(c,e),(a,e)]]
        outline=add("IFCPOLYLINE(("+','.join(vertices+[vertices[0]])+"))")
        profile=add(f"IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,{outline})")
        solid=add(f"IFCEXTRUDEDAREASOLID({profile},{axis(0 if h else -.3)},{up},{h or .3})")
        rep=add(f"IFCSHAPEREPRESENTATION({ctx},'Body','SweptSolid',({solid}))")
        shape=add(f"IFCPRODUCTDEFINITIONSHAPE($,$,({rep}))")
        obj=add(f"IFCBUILDING({guid()},$,{quote(k)},$,$,$,{shape},$,.ELEMENT.,$,$,$)")
        buildings.append(obj)
        floors=[add(f"IFCBUILDINGSTOREY({guid()},$,{quote(k+'_'+str(i+1))},$,$,$,$,$,.ELEMENT.,{i*h/n})") for i in range(n)]
        agg(obj,floors)
        attach(obj,'DCD_Layout',dict(LayoutId=f'IFCTEXT({quote(k)})',LayoutType=f'IFCTEXT({quote(names[k]["type"])})',Phase=f'IFCINTEGER({int(names[k]["phase"])})',HeightM=f'IFCREAL({h})',GrossFloorAreaM2=f'IFCREAL({float(area(r)*n)})'))
    agg(site,buildings)
    attach(site,'DCD_Networks',{'json':'IFCTEXT('+quote(json.dumps(network,separators=(',',':')))+')'})
    return """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('ViewDefinition [DesignTransferView]'),'2;1');
FILE_NAME('model.ifc','2026-12-30T00:00:00',('Datum'),('Datum'),'Python','Datum',$);
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
""".replace("'Datum',$);","'Datum','');")+'\n'.join(records)+'\nENDSEC;\nEND-ISO-10303-21;\n'
