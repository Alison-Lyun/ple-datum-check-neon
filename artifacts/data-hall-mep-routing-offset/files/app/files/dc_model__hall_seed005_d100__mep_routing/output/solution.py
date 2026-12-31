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

if __name__=="__main__":export({'room': (27000, 24000), 'cut': (18600, 15600), 'floor': 600, 'ceiling': 3050, 'rows': [('A', 1800, 2400, 1200, 'S', 11000, 21600), ('B', 1800, 5400, 1070, 'N', 11200, 22200), ('C', 1800, 7800, 1200, 'S', 10800, 21800), ('D', 1800, 10800, 1070, 'N', 11200, 22200)], 'racks': [('RACK-A01', 1800, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A02', 2400, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A03', 3000, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A04', 3600, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A05', 4800, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A06', 5400, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A07', 6000, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A08', 6600, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A09', 7200, 2400, 800, 1200, 2000, 'S', 'A', 'N1'), ('RACK-A10', 8000, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A11', 8600, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A12', 9200, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A13', 9800, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A14', 12600, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A15', 13200, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A16', 13800, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A17', 14400, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A18', 15000, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A19', 15600, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A20', 16200, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A21', 18000, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A22', 18600, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A23', 19200, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A24', 19800, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A25', 20400, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-A26', 21000, 2400, 600, 1200, 2000, 'S', 'A', 'C1'), ('RACK-B01', 1800, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B02', 2400, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B03', 3000, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B04', 3600, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B05', 4800, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B06', 5400, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B07', 6000, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B08', 7800, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B09', 8400, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B10', 9000, 5400, 800, 1070, 2000, 'N', 'B', 'N2'), ('RACK-B11', 9800, 5400, 800, 1070, 2000, 'N', 'B', 'N2'), ('RACK-B12', 12600, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B13', 13200, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B14', 15000, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B15', 15600, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B16', 16200, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B17', 18000, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B18', 18600, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B19', 19200, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B20', 19800, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-B21', 20400, 5400, 600, 1070, 2000, 'N', 'B', 'C2'), ('RACK-C01', 1800, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C02', 2400, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C03', 3000, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C04', 3600, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C05', 4800, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C06', 5400, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C07', 6000, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C08', 7800, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C09', 8400, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C10', 9600, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C11', 10200, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C12', 12600, 7800, 800, 1200, 2000, 'S', 'C', 'N1'), ('RACK-C13', 14600, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C14', 15200, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C15', 15800, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C16', 16400, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C17', 18200, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C18', 18800, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C19', 19400, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-C20', 20000, 7800, 600, 1200, 2000, 'S', 'C', 'C1'), ('RACK-D01', 1800, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D02', 2400, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D03', 3000, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D04', 3600, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D05', 4200, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D06', 5400, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D07', 6000, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D08', 6600, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D09', 7200, 10800, 800, 1070, 2000, 'N', 'D', 'N2'), ('RACK-D10', 8000, 10800, 800, 1070, 2000, 'N', 'D', 'N2'), ('RACK-D11', 8800, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D12', 9400, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D13', 10000, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D14', 12600, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D15', 13200, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D16', 13800, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D17', 14400, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D18', 15000, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D19', 15600, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D20', 16200, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D21', 16800, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D22', 18600, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D23', 19200, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D24', 19800, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D25', 20400, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D26', 21000, 10800, 600, 1070, 2000, 'N', 'D', 'C2'), ('RACK-D27', 21600, 10800, 600, 1070, 2000, 'N', 'D', 'C2')], 'crah': [('CRAH-A01', 4200, 2400, 600, 1200, 2000, 'S', 'A'), ('CRAH-A02', 10400, 2400, 600, 1200, 2000, 'S', 'A'), ('CRAH-A03', 17400, 2400, 600, 1200, 2000, 'S', 'A'), ('CRAH-B01', 4200, 5400, 600, 1070, 2000, 'N', 'B'), ('CRAH-B02', 10600, 5400, 600, 1070, 2000, 'N', 'B'), ('CRAH-B03', 16800, 5400, 600, 1070, 2000, 'N', 'B'), ('CRAH-C01', 4200, 7800, 600, 1200, 2000, 'S', 'C'), ('CRAH-C02', 9000, 7800, 600, 1200, 2000, 'S', 'C'), ('CRAH-C03', 17600, 7800, 600, 1200, 2000, 'S', 'C'), ('CRAH-D01', 4800, 10800, 600, 1070, 2000, 'N', 'D'), ('CRAH-D02', 10600, 10800, 600, 1070, 2000, 'N', 'D'), ('CRAH-D03', 18000, 10800, 600, 1070, 2000, 'N', 'D'), ('CRAH-01', 600, 0, 1200, 900, 2000, 'N', 'Wall'), ('CRAH-02', 9000, 0, 1200, 900, 2000, 'N', 'Wall'), ('CRAH-03', 16800, 0, 1200, 900, 2000, 'N', 'Wall'), ('CRAH-04', 25200, 0, 1200, 900, 2000, 'N', 'Wall')], 'pdu': [(23414, 2400, 'S', 'A'), (22805, 5657, 'N', 'B'), (22386, 7800, 'S', 'C'), (23986, 11057, 'N', 'D')], 'panels': [(1800, 6370.0, 4940, 1530, 2000), (7360, 6370.0, 3440, 1530, 2000), (12600, 6370.0, 1340, 1530, 2000), (14560, 6370.0, 6580, 1530, 2000)], 'doors': [(1800, 6470, 60, 1330, 2000), (10740, 6470, 60, 1330, 2000), (12600, 6470, 60, 1330, 2000), (21080, 6470, 60, 1330, 2000)], 'columns': [(7050, 7050), (14250, 7050), (21450, 7050), (7050, 14250), (14250, 14250), (21450, 14250), (7050, 21450), (14250, 21450)], 'heads': [[3733, 1268, False], [13733, 1268, False], [6234, 1269, False], [11232, 1269, False], [18732, 1269, False], [23733, 1269, False], [26232, 1269, False], [1234, 1270, False], [21235, 1270, False], [8735, 1271, False], [16231, 1271, False], [8734, 3766, False], [6233, 3768, False], [11233, 3768, False], [18732, 3768, False], [26231, 3768, False], [1236, 3769, False], [16230, 3769, False], [21235, 3769, False], [3733, 3770, False], [13732, 3770, False], [23732, 3770, False], [1231, 6267, False], [3738, 6267, False], [11236, 6267, False], [13732, 6267, False], [21232, 6267, False], [23735, 6267, False], [26232, 6267, False], [6234, 6268, False], [8733, 6268, False], [16233, 6268, False], [18733, 6268, False], [13257, 7154, True], [16845, 7154, True], [6230, 7155, True], [7829, 7155, True], [15029, 7155, True], [20478, 7155, True], [2282, 7156, True], [4255, 7156, True], [10880, 7156, True], [18664, 7156, True], [1236, 8766, False], [23733, 8766, False], [8734, 8767, False], [13734, 8767, False], [21236, 8767, False], [26230, 8767, False], [3733, 8768, False], [11234, 8768, False], [16230, 8768, False], [6233, 8770, False], [18734, 8770, False], [8733, 11264, False], [21233, 11265, False], [16233, 11266, False], [1235, 11266, False], [26233, 11266, False], [3733, 11267, False], [11232, 11267, False], [13732, 11267, False], [18732, 11267, False], [23733, 11267, False], [6233, 11268, False], [11235, 13764, False], [13733, 13764, False], [6235, 13765, False], [1235, 13766, False], [3735, 13766, False], [21233, 13768, False], [8734, 13769, False], [16232, 13769, False], [23732, 14366, False], [26230, 14367, False], [18732, 14368, False], [6233, 16265, False], [8734, 16266, False], [11234, 16266, False], [13732, 16266, False], [17332, 16266, False], [1236, 16267, False], [3733, 16267, False], [8732, 18766, False], [1231, 18767, False], [3736, 18767, False], [11234, 18767, False], [13732, 18767, False], [17336, 18767, False], [6234, 18769, False], [1236, 21264, False], [13734, 21264, False], [6234, 21265, False], [8734, 21265, False], [11231, 21265, False], [3734, 21266, False], [17333, 21266, False], [8733, 23762, False], [13732, 23764, False], [17334, 23764, False], [6233, 23765, False], [11231, 23765, False], [1234, 23766, False], [3735, 23766, False]], 'entry': 12500, 'margin': 200})
