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

if __name__=="__main__":export({'room': (27000, 21000), 'cut': (27000, 21000), 'floor': 900, 'ceiling': 3600, 'rows': [('A', 1800, 2400, 1200, 'S', 9800, 19200), ('B', 1800, 5400, 1200, 'N', 10000, 19800), ('C', 1800, 7800, 1200, 'S', 9600, 19400), ('D', 1800, 10800, 1200, 'N', 10000, 19800), ('E', 1800, 13200, 1200, 'S', 9800, 19200), ('F', 1800, 16200, 1200, 'N', 9600, 20200)], 'racks': [('RACK-A01', 1800, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A02', 2400, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A03', 3000, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A04', 3600, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A05', 4800, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A06', 5400, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A07', 6000, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A08', 6600, 2400, 800, 1200, 2000, 'S', 'A', 'N1'), ('RACK-A09', 7400, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A10', 8000, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A11', 8600, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A12', 11400, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A13', 12000, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A14', 12600, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A15', 13200, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A16', 13800, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A17', 14400, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A18', 16200, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A19', 16800, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A20', 17400, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A21', 18000, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A22', 18600, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-B01', 1800, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B02', 2400, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B03', 3000, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B04', 3600, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B05', 4800, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B06', 5400, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B07', 6000, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B08', 6600, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B09', 7200, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B10', 7800, 5400, 800, 1200, 2000, 'N', 'B', 'N1'), ('RACK-B11', 8600, 5400, 800, 1200, 2000, 'N', 'B', 'N1'), ('RACK-B12', 11400, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B13', 12000, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B14', 12600, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B15', 13200, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B16', 13800, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B17', 14400, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B18', 15000, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B19', 16800, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B20', 17400, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B21', 18000, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B22', 18600, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-B23', 19200, 5400, 600, 1200, 2000, 'N', 'B', 'C1'), ('RACK-C01', 1800, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C02', 2400, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C03', 3000, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C04', 4200, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C05', 4800, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C06', 5400, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C07', 6000, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C08', 6600, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C09', 7200, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C10', 11400, 7800, 800, 1200, 2000, 'S', 'C', 'N1'), ('RACK-C11', 12200, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C12', 12800, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C13', 13400, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C14', 14000, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C15', 15800, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C16', 17600, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C17', 18200, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C18', 18800, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-D01', 1800, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D02', 2400, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D03', 3000, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D04', 3600, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D05', 4800, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D06', 5400, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D07', 6000, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D08', 6600, 10800, 800, 1200, 2000, 'N', 'D', 'N1'), ('RACK-D09', 7400, 10800, 800, 1200, 2000, 'N', 'D', 'N1'), ('RACK-D10', 8200, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D11', 8800, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D12', 11400, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D13', 12000, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D14', 12600, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D15', 13200, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D16', 13800, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D17', 14400, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D18', 15000, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D19', 16800, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D20', 17400, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D21', 18000, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D22', 18600, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-D23', 19200, 10800, 600, 1200, 2000, 'N', 'D', 'C1'), ('RACK-E01', 1800, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E02', 2400, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E03', 3000, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E04', 3600, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E05', 4800, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E06', 5400, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E07', 6000, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E08', 6600, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E09', 7200, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E10', 7800, 13200, 800, 1200, 2000, 'S', 'E', 'N1'), ('RACK-E11', 8600, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E12', 11400, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E13', 12000, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E14', 12600, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E15', 13200, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E16', 13800, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E17', 14400, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E18', 16200, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E19', 16800, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E20', 17400, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E21', 18000, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-E22', 18600, 13200, 600, 1200, 2000, 'S', 'E', 'C1'), ('RACK-F01', 1800, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F02', 2400, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F03', 3000, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F04', 3600, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F05', 4800, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F06', 5400, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F07', 6000, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F08', 6600, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F09', 7200, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F10', 11400, 16200, 800, 1200, 2000, 'N', 'F', 'N1'), ('RACK-F11', 12200, 16200, 800, 1200, 2000, 'N', 'F', 'N1'), ('RACK-F12', 13000, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F13', 13600, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F14', 14200, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F15', 14800, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F16', 15400, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F17', 17800, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F18', 18400, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F19', 19000, 16200, 600, 1200, 2000, 'N', 'F', 'C1'), ('RACK-F20', 19600, 16200, 600, 1200, 2000, 'N', 'F', 'C1')], 'crah': [('CRAH-A01', 4200, 2400, 600, 1200, 2000, 'S', 'A'), ('CRAH-A02', 9200, 2400, 600, 1200, 2000, 'S', 'A'), ('CRAH-A03', 15600, 2400, 600, 1200, 2000, 'S', 'A'), ('CRAH-B01', 4200, 5400, 600, 1200, 2000, 'N', 'B'), ('CRAH-B02', 9400, 5400, 600, 1200, 2000, 'N', 'B'), ('CRAH-B03', 16200, 5400, 600, 1200, 2000, 'N', 'B'), ('CRAH-C01', 3600, 7800, 600, 1200, 2000, 'S', 'C'), ('CRAH-C02', 9000, 7800, 600, 1200, 2000, 'S', 'C'), ('CRAH-C03', 14600, 7800, 600, 1200, 2000, 'S', 'C'), ('CRAH-D01', 4200, 10800, 600, 1200, 2000, 'N', 'D'), ('CRAH-D02', 9400, 10800, 600, 1200, 2000, 'N', 'D'), ('CRAH-D03', 16200, 10800, 600, 1200, 2000, 'N', 'D'), ('CRAH-E01', 4200, 13200, 600, 1200, 2000, 'S', 'E'), ('CRAH-E02', 9200, 13200, 600, 1200, 2000, 'S', 'E'), ('CRAH-E03', 15600, 13200, 600, 1200, 2000, 'S', 'E'), ('CRAH-F01', 4200, 16200, 600, 1200, 2000, 'N', 'F'), ('CRAH-F02', 9000, 16200, 600, 1200, 2000, 'N', 'F'), ('CRAH-F03', 17200, 16200, 600, 1200, 2000, 'N', 'F'), ('CRAH-01', 600, 0, 1200, 900, 2000, 'N', 'Wall'), ('CRAH-02', 9000, 0, 1200, 900, 2000, 'N', 'Wall'), ('CRAH-03', 16800, 0, 1200, 900, 2000, 'N', 'Wall'), ('CRAH-04', 25200, 0, 1200, 900, 2000, 'N', 'Wall')], 'pdu': [(21014, 2400, 'S', 'A'), (21586, 5787, 'N', 'B'), (21205, 7800, 'S', 'C'), (21586, 11187, 'N', 'D'), (21014, 13200, 'S', 'E'), (22005, 16587, 'N', 'F')], 'panels': [(1800, 6500.0, 7800, 1400, 2000), (11400, 6500.0, 8000, 1400, 2000), (1800, 11900.0, 8000, 1400, 2000), (11400, 11900.0, 7800, 1400, 2000)], 'doors': [(1800, 6600, 60, 1200, 2000), (9540, 6600, 60, 1200, 2000), (11400, 6600, 60, 1200, 2000), (19340, 6600, 60, 1200, 2000), (1800, 12000, 60, 1200, 2000), (9740, 12000, 60, 1200, 2000), (11400, 12000, 60, 1200, 2000), (19140, 12000, 60, 1200, 2000)], 'columns': [(8400, 8400), (16800, 8400), (25200, 8400), (8400, 16800), (16800, 16800), (25200, 16800)], 'heads': [[7481, 1511, False], [19485, 1511, False], [16486, 1512, False], [4481, 1513, False], [10482, 1513, False], [13484, 1514, False], [22485, 1514, False], [25488, 1514, False], [1479, 1515, False], [13483, 4512, False], [22489, 4513, False], [25487, 4513, False], [1482, 4514, False], [4479, 4514, False], [10486, 4514, False], [16483, 4514, False], [7482, 4515, False], [19486, 4516, False], [2276, 7217, True], [9679, 7217, True], [11879, 7217, True], [19282, 7218, True], [4743, 7219, True], [14345, 7219, True], [7213, 7220, True], [16816, 7220, True], [4483, 7511, False], [16487, 7511, False], [25489, 7512, False], [10481, 7513, False], [19483, 7513, False], [1480, 7515, False], [13485, 7515, False], [22485, 7515, False], [7481, 7516, False], [1479, 10512, False], [4483, 10512, False], [10483, 10513, False], [13481, 10513, False], [22487, 10513, False], [25485, 10513, False], [7478, 10514, False], [16487, 10514, False], [19483, 10514, False], [7211, 12616, True], [9679, 12616, True], [11879, 12616, True], [14347, 12616, True], [16814, 12616, True], [2277, 12617, True], [4744, 12617, True], [19282, 12617, True], [7482, 13509, False], [16483, 13510, False], [19485, 13510, False], [4481, 13512, False], [10483, 13513, False], [1479, 13514, False], [13483, 13514, False], [22485, 13514, False], [25487, 13514, False], [25488, 16452, False], [1481, 16507, False], [13485, 16507, False], [16422, 16507, False], [10483, 16509, False], [22487, 16509, False], [4479, 16510, False], [19486, 16511, False], [7481, 16512, False], [4483, 19510, False], [10481, 19510, False], [16487, 19510, False], [25487, 19511, False], [1480, 19512, False], [7478, 19512, False], [13484, 19513, False], [19484, 19513, False], [22485, 19513, False]], 'entry': 9900, 'margin': 200})
