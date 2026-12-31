# Copyright 2027 Datum Check contributors. Apache-2.0.
"""IFC4 build from a drawing survey. Coordinates in mm in native IFC placements."""
import sys,itertools,uuid
from pathlib import Path
import ifcopenshell as io
def layout(d):
    items=[]
    def box(cls,kind,tag,x,y,z,w,b,h,f='S',**props):
        assert min(w,b,h)>0
        items.append((cls,kind,tag,(x,y,z,x+w,y+b,z+h),f,props))
    for tag,x,y,w,b,h,f,row,t in d['racks']:
        box('Furniture','Rack',tag,x,y,0,w,b,h,f,Row=row,RackType=t,Facing=f,Width=w,Depth=b,Height=h)
    for tag,x,y,w,b,h,f,row in d['crah']:
        box('UnitaryEquipment','CRAH',tag,x,y,0,w,b,h,f,Row=row,Facing=f)
    for i,(x,y,f,row) in enumerate(d['pdu'],1):
        box('ElectricDistributionBoard','PDU',f'PDU-{i:02}',round(x/100)*100,y,0,762,813,1959,f,Row=row,Facing=f)
    for i,(x,y) in enumerate(d['columns'],1):
        box('Column','Column',f'Column-{i}',x-300,y-300,0,600,600,d['ceiling'])
    w,h=d['room']
    X,Y=d['cut']
    box('Slab','AccessFloor','Floor',0,0,-35,w,Y,35)
    if h>Y:box('Slab','AccessFloor','Return',0,Y,-35,X,h-Y,35)
    for i,(x,y,w,b,z) in enumerate(d['panels'],1):
        box('Plate','ContainmentRoof',f'Roof-{i}',x,y,z,w,b,55.5)
    for i,(x,y,w,b,z) in enumerate(d['doors'],1):
        box('Door','ContainmentDoor',f'End-{i}',x,y,0,w,b,z)
    for i,(x,y,low) in enumerate(d['heads'],1):
        z=d['panels'][0][4]-110 if low else d['ceiling']-25.4
        box('FireSuppressionTerminal','Sprinkler',f'Head-{i}',x-15,y-15,z,30,30,25,'S',DeflectorElevation=z,InAisle=low)
    rows=[(y+b/2,x,end) for row,x,y,b,f,west,end in d['rows']]
    entry=d['entry']
    deep=d['floor']
    for cls,name,service,width,thick,z in [
      ('CableCarrierSegment','CableTray','Tray',683,127,-125),
      ('CableCarrierSegment','Busway','Busway',128,147,80-deep),
      ('PipeSegment','ChilledWater','CHW',168.3,168.3,-300)]:
        def segment(x,y,w,b,axis):
            box(cls,name,service+'-'+str(len(items)),x,y,z-thick/2,w,b,thick,
                Service=service,Width=width,Height=thick,Elevation=z,Length=w if axis=='X' else b,Axis=axis)
        water=service=='CHW'
        far=service=='Busway' and deep<650
        offset=400 if far else -400 if service=='Tray' and deep<650 else 0
        tap=entry+offset
        spine=max(end for _,_,end in rows)-900 if far else (550 if service=='Tray' and deep<650 else 1250)
        branches=[]
        if water:
            edge=max(x+w/2 for _,x,y,w,b,*_ in d['crah'])
            branches.append((1450,edge))
            pending=rows[1:]
        else:pending=rows[:]
        while pending:
            first=pending.pop(0)
            last=first
            while pending and pending[0][0]-first[0]<4200:last=pending.pop(0)
            mid=(first[0]+last[0])/2
            if abs(mid-entry)<900 and not offset:mid=entry
            if deep<650:mid+=400 if far else -400 if not water else 0
            branches.append((mid,1300 if far else max(first[2],last[2])-(0 if water else 2400-d.get("margin",0))))
        lo=min(tap,min(y for y,e in branches))
        hi=max(tap,max(y for y,e in branches))
        half=width/2
        segment(spine-half,lo-half,width,hi-lo+width,'Y')
        segment(0,tap-half,spine-half,width,'X')
        for y,e in branches:
            if far:segment(e,y-half,spine-half-e,width,'X')
            else:segment(spine+half,y-half,e-spine-half,width,'X')
    return items
def model(d):
    f=io.file(schema='IFC4')
    def obj(name,*args,**kw):return f.create_entity('Ifc'+name,*args,**kw)
    ids=itertools.count()
    def root(cls,name,**kw):
        gid=io.guid.compress(uuid.uuid5(uuid.NAMESPACE_URL,'datum/ifc/'+str(next(ids))).hex)
        return obj(cls,GlobalId=gid,Name=name,**kw)
    def axis(x=0,y=0,z=0,s=1.):
        return obj('Axis2Placement3D',obj('CartesianPoint',(float(x),float(y),float(z))),obj('Direction',(0.,0.,1.)),obj('Direction',(s,0.,0.)))
    ctx=obj('GeometricRepresentationContext',None,'Model',3,1e-5,axis())
    units=obj('UnitAssignment',[obj('SIUnit',UnitType='LENGTHUNIT',Prefix='MILLI',Name='METRE')])
    parent=root('Project','Coordination',UnitsInContext=units,RepresentationContexts=[ctx])
    for kind in ('Site','Building','BuildingStorey'):
        p=root(kind,kind,ObjectPlacement=obj('LocalPlacement',getattr(parent,'ObjectPlacement',None),axis()),CompositionType='ELEMENT')
        root('RelAggregates','Spatial',RelatingObject=parent,RelatedObjects=[p])
        parent=p
    elements=[]
    for cls,kind,tag,(a,b,c,x,y,z),facing,props in layout(d):
        w=(x-a)/2
        h=(y-b)/2
        loc=obj('LocalPlacement',parent.ObjectPlacement,axis(a+w,b+h,c,-1. if facing=='N' else 1.))
        pts=[obj('CartesianPoint',p) for p in [(-w,-h),(w,-h),(w,h),(-w,h),(-w,-h)]]
        pr=obj('ArbitraryClosedProfileDef','AREA',None,obj('Polyline',pts))
        solid=obj('ExtrudedAreaSolid',pr,axis(),obj('Direction',(0.,0.,1.)),float(z-c))
        rep=obj('ShapeRepresentation',ctx,'Body','SweptSolid',[solid])
        e=root(cls,tag,ObjectType=kind,Tag=tag,ObjectPlacement=loc,Representation=obj('ProductDefinitionShape',Representations=[rep]))
        e.PredefinedType={'Column':'COLUMN','Slab':'FLOOR','Door':'DOOR','FireSuppressionTerminal':'SPRINKLER','PipeSegment':'RIGIDSEGMENT'}.get(cls,'USERDEFINED')
        elements.append(e)
        attrs=[]
        for key,val in dict(Tag=tag,**props).items():
            tp={str:'Label',bool:'Boolean',int:'Real',float:'Real'}[type(val)]
            attrs.append(obj('PropertySingleValue',key,None,obj(tp,float(val) if tp=='Real' else val),None))
        ps=root('PropertySet','Pset_DCM_'+('Route' if 'Service' in props else kind),HasProperties=attrs)
        root('RelDefinesByProperties','Data',RelatedObjects=[e],RelatingPropertyDefinition=ps)
    root('RelContainedInSpatialStructure','Fit out',RelatedElements=elements,RelatingStructure=parent)
    f.header.file_name.time_stamp='1970-01-01T00:00:00'
    f.header.file_name.name='model.ifc'
    return f
def export(data):
    target=Path(sys.argv[1] if len(sys.argv)>1 else 'output/model.ifc')
    target.parent.mkdir(parents=True,exist_ok=True)
    f=model(data)
    f.write(str(target))
