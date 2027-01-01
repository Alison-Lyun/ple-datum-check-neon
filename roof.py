# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Linear shear panels and axial members for orthogonal roof coordination studies."""
import numpy as np
import re, math, sys, json, tempfile
from pathlib import Path
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu
import ifcopenshell, openpyxl, ezdxf, pymupdf

def panel_model(mask,step,bay,frames,axial,loads,stiffness,band=None):
    # Coordinate grid in feet, displacements in inches, forces in kips.
    nx,ny=mask.shape
    stride=int(round(bay/step));assert not ny%stride
    ny//=stride
    shape=(nx+1,ny+1)
    nd=2*math.prod(shape)
    ix=[];iy=[];val=[];bars=[];panels=[];springs=[]
    def node(i,j,a):return 2*(i*(ny+1)+j)+a
    def term(ids,b,k):
        for i,u in zip(ids,b):
            for j,v in zip(ids,b):
                ix.append(i);iy.append(j);val.append(k*u*v)
    for i in range(nx+1):
        for j in range(ny+1):
            for a,count,pitch,ea,edge in [(0,nx,step,axial[1],j in (0,ny)),(1,ny,bay,axial[0],i in (0,nx))]:
                if (j if a else i)==count:continue
                ends=[node(i,j,a),node(i+1-a,j+a,a)]
                k=(ea+edge*axial[2])/(12*pitch)
                term(ends,[-1,1],k)
                if edge:
                    mid=(j+.5)*bay if a else (i+.5)*step
                    wall=i*step if a else j*bay
                    near=any(ax==a and wall==w and lo-bay<=mid<=hi+bay for ax,w,lo,hi,_ in frames)
                    bars.append((a,ends,k,near))
            if i==nx or j==ny:continue
            strip=mask[i,j*stride:(j+1)*stride]
            if not strip.all():continue
            ids=[node(i+x,j+y,a) for x,y in [(0,0),(1,0),(1,1),(0,1)] for a in (0,1)]
            u=1/(24*bay);v=1/(24*step)
            B=np.array([-u,-v,-u,v,u,v,u,-v])
            inner=band is not None and j==0 and band[0]<=i*step<band[1]
            modulus=band[2] if inner else stiffness
            term(ids,B,modulus*step*bay*144)
            panels.append((ids,B,modulus,inner))
    for a,w,lo,hi,k in frames:
        for x in (lo,hi):
            i,j=(w,x) if a else (x,w)
            n=node(round(i/step),round(j/bay),a)
            term([n],[1],k/2);springs.append((n,k/2))
    for n in range(nd):term([n],[1],1e-7)
    K=coo_matrix((val,(ix,iy)),shape=(nd,nd)).tocsc()
    solve=splu(K).solve
    X,Y=np.indices(shape)
    def weights(q,n):return np.where((q==0)|(q==n),.5,1.)
    result=[];ratios=[];loss=0;diagnostics={}
    for scenario,a,force,wind,ecc,amp in loads:
        # r runs along the applied force. q is perpendicular to it.
        r,n=(Y,ny) if a else (X,nx)
        q,m=(X,nx) if a else (Y,ny)
        line=((r==0)|(r==n)).astype(float) if wind else weights(r,n)
        dist=weights(q,m)*line
        dist/=dist.sum()
        offset=q/m-.5
        values=[];relative=[];residual=[]
        for e in ([-ecc,ecc] if not wind else [0,-ecc,ecc]):
            F=np.zeros(nd)
            applied=force*(.75 if wind and e else 1)
            F[a::2]=(applied*dist*(1+e*offset/(dist*offset**2).sum())).ravel()
            pressure=F[a::2].reshape(shape)
            assert np.isclose(pressure.sum(),applied)
            assert np.isclose((pressure*offset).sum(),applied*e)
            if wind:assert not pressure[(r>0)&(r<n)].any()
            D=solve(F)
            assert np.max(np.abs(K@D-F))<1e-5
            loss=max(loss,abs(D[a::2].sum()*1e-7/applied))
            zones=[0.,0.]
            for ids,B,modulus,inner in panels:
                zones[inner]=max(zones[inner],abs(B@D[ids])*modulus*12000)
            shear=max(zones)
            movement=max(abs(D[a::2]))
            avg=np.mean([abs(D[h]) for h,k in springs if h%2==a])
            # Separate panel distortion from translation and rotation of the supporting lines.
            u=D[a::2]
            y=q.ravel()/m
            left,right=(np.mean(u[y==i]) for i in (0,1))
            relative.append(float(max(abs(u-left-(right-left)*y))))
            drift=relative[-1]
            assert drift<=2*movement+1e-8
            ratios.append(relative[-1]/avg)
            reaction=sum(k*D[h] for h,k in springs if h%2==a)
            residual.append(float(abs(reaction+u.sum()*1e-7-applied)/applied))
            assert residual[-1]<1e-6

            chord=max(abs(D[h]-D[l])*k for axis,(h,l),k,near in bars if axis!=a)
            drag=max(abs(D[h]-D[l])*k for axis,(h,l),k,near in bars if axis==a and near)
            values.append([shear,drift,chord,drag*amp,*zones])
        diagnostics[scenario]=(max(relative),max(residual),*np.max(values,axis=0)[4:])
        result.append([scenario,'XY'[a],*map(float,np.max(values,axis=0)[:4])])
    return result,float(max(ratios)),float(loss),diagnostics

def geometry(root,step):
    model=ifcopenshell.open(str(next(root.rglob('*.ifc'))))
    def bounds(obj):
        x,y,_=obj.ObjectPlacement.RelativePlacement.Location.Coordinates
        solid=obj.Representation.Representations[0].Items[0]
        P=solid.SweptArea
        if P.is_a('IfcRectangleProfileDef'):
            a,b=P.XDim/2,P.YDim/2
            box=[x-a,y-b,x+a,y+b]
        else:
            pts=np.array([p.Coordinates for p in P.OuterCurve.Points])+[x,y]
            box=[*pts.min(axis=0),*pts.max(axis=0)]
        return tuple(round(float(v)/304.8,5) for v in [*box,solid.Depth])
    x,y,W,H,_=bounds(model.by_type('IfcSlab')[0])
    assert x==y==0
    mask=np.ones((round(W/step),round(H/step)),bool)
    holes=[]
    for obj in model.by_type('IfcOpeningElement'):
        a,b,c,d,_=bounds(obj)
        holes.append((a,b,c,d))
        mask[math.floor(a/step):math.ceil(c/step),math.floor(b/step):math.ceil(d/step)]=False
    eq={o.Name:bounds(o) for o in model.by_type('IfcBuildingElementProxy')}
    parapet=max(bounds(o)[4] for o in model.by_type('IfcWall'))
    return W,H,mask,holes,eq,parapet

def rectangles(mask,step,transpose):
    grid=mask.T if transpose else mask
    runs={};rects=[]
    for i,col in enumerate(grid):
        edges=np.flatnonzero(np.diff(np.r_[False,col,False].astype(int)))
        current={}
        for a,b in edges.reshape(-1,2):
            if (a,b) in runs:r=runs[a,b];r[2]=i+1
            else:r=[i,int(a),i+1,int(b)];rects.append(r)
            current[a,b]=r
        runs=current
    return [[step*r[k] for k in ([1,0,3,2] if transpose else [0,1,2,3])] for r in rects]

def drift_fields(W,H,eq,parapet,pg,gamma,pf):
    rows={};hb=pf/gamma
    for name,(x,y,r,t,h) in {**eq,'PARAPET':(0,0,W,H,parapet)}.items():
        clear=h-hb
        if clear<=0:continue
        def height(length):return max(0,.43*max(20,length)**(1/3)*(pg+10)**.25-1.5)
        for side,pos,fetch,length,sign in [('W',x,x,r-x,-1),('E',r,W-r,r-x,1),('N',t,H-t,t-y,1),('S',y,y,t-y,-1)]:
            if name=='PARAPET':hd=.75*height(length);sign=-sign
            else:hd=max(.75*height(fetch),height(length))
            width=4*hd if hd<=clear else min(4*hd**2/clear,8*clear)
            rows[name,side]=(gamma*min(hd,clear),pos,pos+sign*width)
    return rows

def roof(root,dest,priority,brief_path):
    text=brief_path.read_text()
    def one(glob):
        p,=[p for p in root.rglob(glob) if 'archive' not in str(p).lower() and 'superseded' not in str(p).lower()]
        return p
    def pdf(glob):
        p=one(glob)
        with pymupdf.open(p) as d:return ' '.join(' '.join(page.get_text().split()) for page in d)
    e=pdf('*Structural_Design_Criteria_Roof*.pdf')
    lat=pdf('*Lateral_Analysis_Report*.pdf').replace(',','')
    cat=pdf('*Steel_Deck_Catalogue*.pdf').replace(',','')
    trans=pdf('*Document_Transmittal*.pdf')
    reg=openpyxl.load_workbook(one('constraint_register*EMPLATE.xlsx'))
    wb=openpyxl.load_workbook(one('deck_design*EMPLATE.xlsx'))
    def num(src,pattern):
        m=re.search(pattern+r'\s*([\d.]+\d|\d)',src,re.I)
        if not m:raise ValueError(pattern)
        return float(m[1])
    step=num(e,'joist lines in the x direction .a')
    bay=num(lat,'Drag struts extend not less than one bay .')
    W,H,mask,holes,eq,parapet=geometry(root,step)
    area=float(mask.sum()*step**2)
    rects=min([rectangles(mask,step,t) for t in [False,True]],key=len)
    assert len(rects)<=num(e,r"not more than (?=[0-9]+ rectangles)")
    assert abs(sum((c-a)*(d-b) for a,b,c,d in rects)-area)<1e-5
    pg=num(e,'pg =');ce=num(e,'Ce =');ct=num(e,'Ct =');imp=num(e,'Snow importance factor Is')
    gamma=min(30,.13*pg+14);pf=.7*ce*ct*imp*pg
    lr=num(e,'unreduced roof live load Lr =')
    qh=num(e,r'V\^2: qh = [^=]+=')
    width=num(e,'giving a =')
    sds=num(e,'short period SDS');ie=num(e,'Seismic importance factor Ie')
    R=num(e,r'frames\) R');om=num(e,'Omega_0')
    dead=num(e,'effective seismic weight is')
    snowShare=num(e,'In addition,')/100
    w=dead+(snowShare*pf if pf>num(e,'flat roof snow load exceeds') else 0)
    fpx=w*W*H/1000*sds*ie*min(.4,max(.2,1/R))
    wx,wy=[num(lat,rf'Along {d} \(normal to [^)]+\)') for d in 'xy']
    frames=[('XY'.index(a),float(wall),float(lo),float(hi),float(k)) for a,wall,lo,hi,k in re.findall(r'BF-\w+ ([XY]) grid \w+ \([xy] = (\d+) ft\) (\d+) (\d+) \w+ - \w+ ([\d.]+)',lat)]
    assert frames and len({tuple(r) for r in frames})==len(frames)
    axial=[num(lat,p) for p in (r'chord area used for in-plane axial stiffness\) [\d.]+','Joist girder [\\d.]+',r'Perimeter edge member \([^)]+\) [\d.]+')]
    dx=num(e,'eccentricity of');twist=num(lat,'eccentricity of')
    loads=[]
    for ident,kind,axis in re.findall(r'`(S\d+)` (wind|seismic) along ([xy])',text):
        a='xy'.index(axis);wind=kind=='wind'
        loads.append((ident,a,[wx,wy][a] if wind else fpx,wind,twist if wind else dx,om if 'collectors amplified' in text.split('`'+ident+'`')[-1][:75] else 1))
    assert len(loads)>=4 and len({case[0] for case in loads})==len(loads)
    drifts=drift_fields(W,H,eq,parapet,pg,gamma,pf)
    for row in list(wb['Drifts'].rows)[1:]:
        for cell,v in zip(row[2:],drifts[row[0].value,row[1].value]):cell.value=v
    peaks=[max(v[0] for (k,_),v in drifts.items() if check(k)) for check in [lambda k:'MEP' in k,lambda k:k=='PARAPET',lambda k:k.startswith(('RTU','SCR'))]]
    collateral=num(e,'Collateral dead load, total')
    roofing=num(e,'Roofing, insulation and cover board')
    uplift=num(e,'corner zone 3 -[\\d.]+ -[\\d.]+ -')
    phi=num(e,'phi_d =');pull=num(e,'phi_t =')
    shapes={int(g):list(map(float,[t,wt,I,sn])) for g,t,wt,I,sp,sn in re.findall(r'(\d+) (0\.\d+) (\d\.\d+) (0\.\d+) (0\.\d+) (0\.\d+)',cat.split('Table 2-1 Section')[0])}
    cap={int(g):float(p) for g,t,p in re.findall(r'(\d+) (0\.\d+) (\d+)',cat.split('6.2 Pull-over')[-1].split('Table 6-1')[0])}
    stock=list(openpyxl.load_workbook(one('*Stock*.xlsx'),data_only=True).active.values)
    lead=num(' '.join(str(r[1]) for r in stock),'release-to-site allowance is')
    available={r[0]:r[3] for r in stock if r[0] in shapes and r[3]<=lead}
    prices=openpyxl.load_workbook(one('*Cost*Roof*.xlsx'),data_only=True)
    rates={r[0]:r[2] for r in prices['Rates'].values if isinstance(r[2],(float,int))}
    indirect=sum(r[2]*(len(rects) if 'Rectangle' in r[0] else 1) for r in prices['Indirects'].values if isinstance(r[2],(float,int)))
    def price(match):return next(v for k,v in rates.items() if match in k)
    rows=[];options=[]
    for g in available:
        t,wt,I,sn=shapes[g]
        gravity=[wt+collateral+v for v in [lr,*[pf+p for p in peaks]]]
        resistance=1000*num(cat,'Fy =')/num(e,'Omega_b =')*sn/(step**2*1.2)
        up=uplift-.9*(roofing+wt)
        for n,values in re.findall(r'36/(\d+) SCREW-10 ([\d. ]+)',cat.split(f'Gage {g} Support pattern')[-1].split('Table 5-')[0]):
            n=int(n)
            if n<num(e,'not less than the 36/'):continue
            pairs=list(map(float,values.split()))
            for ns,(S,G) in enumerate(zip(pairs[::2],pairs[1::2]),2):
                if ns<num(e,'and not less than (?=\\d+ sidelap)'):continue
                U=pull*cap[g]*n/(step*3)
                cost=area*(price(f', {g} gage')+(price('Support fastener')*n+price('SCREW-10')*ns)/(step*3))+indirect
                options.append((max(max(gravity)/resistance,up/U),cost,g,n,ns,S,G,gravity,resistance,up,U))
    if not options:raise ValueError('no schedule candidates')
    for first,cost,g,n,ns,S,G,gravity,resistance,up,U in sorted(options):
        if first>1 and rows:break
        lateral,ratio,loss,diagnostics=panel_model(mask,step,bay,frames,axial,loads,G)
        limits=[phi*S,num(e,'must not exceed (?=\\d+\\.\\d+ in\\. The computed)'),num(lat,'capacity of the chord line is'),num(lat,'and of the collector')]
        demands={**{f'S{i+1:02}':v/resistance for i,v in enumerate(gravity)},'S09':up/U}
        for case,axis,*values in lateral:demands[case]=max(a/b for a,b in zip(values,limits))
        key=max(demands,key=demands.get)
        penalty=max(0,demands[key]-1,loss/.02-1)
        rows.append(((penalty,cost if priority=='COST' else demands[key],cost),g,n,ns,lateral,ratio,loss,key,gravity,resistance,up,U,limits,G,diagnostics))
    quality,g,n,ns,lateral,ratio,loss,key,gravity,resistance,up,U,limits,G,diagnostics=min(rows,key=lambda r:r[0])
    # Screen a symmetric, one-girder-bay strip on the stiffer X frame line.
    # Both patterns share deck gauge and support fasteners. No panel straddles a transition.
    strip=None
    inset=round(W/(4*step))*step
    first_box=next((r for r in rects if r[:3]==[0,0,W] and r[3]>bay),None)
    extra=sum(r[2]*(3 if 'Rectangle' in r[0] else 1) for r in prices['Indirects'].values if str(r[0]).startswith(('Rectangle','Zone','Pattern')) and isinstance(r[2],(float,int)))
    if first_box and inset>width and W>2*inset and len(rects)+3<=num(e,r"not more than (?=[0-9]+ rectangles)"):
        choices=[o for o in options if o[0]<=1 and o[2]==g and o[3]==n]
        for _,base_cost,_,_,outer,S1,G1,*_ in choices:
            for _,_,_,_,inner,S2,G2,*_ in choices:
                if inner>=outer:continue
                plan,rat,regloss,diag=panel_model(mask,step,bay,frames,axial,loads,G1,(inset,W-inset,G2))
                controlling={}
                for case,axis,_,d,c,f in plan:
                    controlling[case]=max(diag[case][2]/(phi*S1),diag[case][3]/(phi*S2),d/limits[1],c/limits[2],f/limits[3])
                peak=max(controlling.values())
                estimate=base_cost+extra+(W-2*inset)*bay*(inner-outer)*price('SCREW-10')/(step*3)
                rank=(max(0,peak-.95,regloss/.02-1),estimate if priority=='COST' else peak,estimate)
                if rank>=quality:continue
                quality=rank
                G,ns,limits[0]=G1,outer,phi*S1
                lateral,ratio,loss,diagnostics=plan,rat,regloss,diag
                strip=(inner,G2,phi*S2)
                key=max(controlling,key=controlling.get)
    if strip:
        rects.remove(first_box)
        rects.extend([[0,bay,W,first_box[3]],[0,0,inset,bay],[W-inset,0,W,bay]])
    inner_area=(W-2*inset)*bay if strip else 0
    assert abs(sum((c-a)*(d-b) for a,b,c,d in rects)+inner_area-area)<1e-5
    # Compare the tabulated baseline with the catalogue's underlying formula.
    t0=num(cat,'t_20 =')
    factor=shapes[g][0]/t0
    check_G=num(cat,"G' =")*factor**.90*(n/4)**.45*(1+.35*(ns-2))
    assert abs(G-check_G)<.11 and loss<.02
    classification='FLEXIBLE' if ratio>2 else 'SEMI-RIGID'
    # The zone schedule compares deck demand to deck resistance. Frame checks remain
    # in the structural envelope, including any unresolved exceedance.
    envelope=key
    zone_checks={**{f'S{i+1:02}':v/resistance for i,v in enumerate(gravity)},'S09':up/U}
    zone_checks.update({r[0]:diagnostics[r[0]][2]/limits[0] for r in lateral})
    key=max(zone_checks,key=zone_checks.get)
    snowstudy=pdf('*Snow_Case_Study*.pdf')
    risk=re.search(r'ground snow load reported in section [0-9]+ is determined on a Risk Category ([IV]+) basis',snowstudy)[1]
    screens={k:(v[1]+v[3])/2 for k,v in eq.items() if k.startswith('SCR')}
    locations=', '.join(f'{k} at y = {v:g} ft' for k,v in screens.items())
    basis=[pg,ce,ct,imp,pf,gamma,lr,qh,width,sds,ie,R,w,fpx,wx,wy,classification]
    assert len(basis)==wb['DesignBasis'].max_row-1
    for i,v in enumerate(basis,2):wb['DesignBasis'].cell(i,2,v)
    drawing=ezdxf.new('R2010',units=ezdxf.units.FT);space=drawing.modelspace()
    for layer,color in [('S-DECK-ZONE',4),('S-DECK-TEXT',3),('S-OPENING',1),('S-FRAMING',8)]:
        drawing.layers.add(layer,color=color)
    for x in np.arange(0,W+.01,step):space.add_line((x,0),(x,H),dxfattribs={'layer':'S-FRAMING'})
    for y in np.arange(0,H+.01,bay):space.add_line((0,y),(W,y),dxfattribs={'layer':'S-FRAMING'})
    def poly(box,layer):
        a,b,c,d=box
        space.add_lwpolyline([(a,b),(c,b),(c,d),(a,d)],close=True,dxfattribs={'layer':layer})
    for box in holes:poly(box,'S-OPENING')
    zone='Z01'
    for box in rects:
        wb['Zones'].append([zone,*box,g,f'36/{n}','SCREW-10',ns])
        poly(box,'S-DECK-ZONE')
    a,b,c,d=max(rects,key=lambda r:(r[2]-r[0])*(r[3]-r[1]))
    for i,label in enumerate([zone,f'{g} GA   36/{n}',f'SCREW-10 x {ns}']):
        space.add_text(label,height=1.3,dxfattribs={'layer':'S-DECK-TEXT'}).set_placement((a+1,(b+d)/2+2-2*i))
    for row in lateral:wb['Diaphragm'].append(row+[classification])
    wb['CalcSummary'].append([zone,key,max(diagnostics[r[0]][2] for r in lateral),limits[0],max(gravity),resistance,up,U])
    extra_note=''
    if strip:
        inner,G2,S2=strip
        box=[inset,0,W-inset,bay]
        wb['Zones'].append(['Z02',*box,g,f'36/{n}','SCREW-10',inner])
        poly(box,'S-DECK-ZONE')
        for i,label in enumerate(['Z02',f'{g} GA   36/{n}',f'SCREW-10 x {inner}']):
            space.add_text(label,height=1.3,dxfattribs={'layer':'S-DECK-TEXT'}).set_placement((inset+1,bay/2+2-2*i))
        edge=num(e,'perimeter zone 2 -[0-9.]+ -[0-9.]+ -')-.9*(roofing+wt)
        inner_checks={'S01':gravity[0]/resistance,'S09':edge/U}
        for k,match in [('S02',('MEP',)),('S03',('PARAPET',)),('S04',('RTU','SCR'))]:
            surcharge=0
            for (name,face),(peak,start,end) in drifts.items():
                if not name.startswith(match):continue
                x,y,r,t,h=eq.get(name,(0,0,W,H,parapet))
                if face in 'WE':
                    if y>=bay or t<=0:continue
                    low,high=inset,W-inset
                else:
                    if x>=W-inset or r<=inset:continue
                    low,high=0,bay
                if max(low,min(start,end))>=min(high,max(start,end)):continue
                surcharge=max(surcharge,peak*(1-max(0,low-start,start-high)/abs(end-start)))
            inner_checks[k]=(wt+collateral+pf+surcharge)/resistance
        inner_gravity=max(inner_checks[k] for k in ['S01','S02','S03','S04'])*resistance
        inner_checks.update({r[0]:diagnostics[r[0]][3]/S2 for r in lateral})
        governing=max(inner_checks,key=inner_checks.get)
        wb['CalcSummary'].append(['Z02',governing,max(diagnostics[r[0]][3] for r in lateral),S2,inner_gravity,resistance,edge,U])
        extra_note=f' Z02 covers {inner_area:g} sf of the total with {inner} sidelaps per span at {G2:g} kip/in, governed by {governing}. It softens the middle of the first bay to reduce peak drag while keeping corner fastening. Both patterns align with full panels.'
    count=area/(step*3)
    for item,value,unit in [(f'deck area {g} gage',area,'sf'),('support fasteners',n*count,'ea'),('sidelap connectors',ns*count+(strip[0]-ns)*inner_area/(step*3) if strip else ns*count,'ea')]:
        wb['BOM'].append([item,value,unit])
    spec=one('*Structural_Design_Criteria_Roof*.pdf').name.split('_')[0]
    analysis=one('*Lateral_Analysis_Report*.pdf').name.split('_')[0]
    manual='NORDECK B-36 Roof Deck Design Manual'
    def register(doc,clause,value,scope):reg['Register'].append([doc,clause,str(value),scope])
    for clause,value,scope in [
        ('1.2','UFC modifications govern','load basis'),('1.3','Table E-1','live load'),('1.5','excluded','thermal effects'),
        ('2.1','III','risk'),('2.1',imp,'snow importance'),('2.1',ie,'seismic importance'),('2.2','single application','snow importance'),
        ('3',f'{collateral} psf','collateral'),('3',f'{roofing} psf','roofing'),('3.1','curb support','equipment'),
        ('4.1',f'{lr} psf','roof live'),('4.2',f'{lr} psf','unreduced deck load'),('4.4','envelope','snow and live'),
        ('5.1',f'{pg} psf','ground snow'),('5.1',ce,'exposure'),('5.1',ct,'thermal'),('5.1',f'{pf:.2f} psf','balanced snow'),
        ('5.2',f'{gamma:.2f} pcf','snow density'),('5.3',f'{pf/gamma:.3f} ft','balanced depth'),
        ('5.4.1','20 ft','minimum fetch'),('5.4.2','triangular with truncation','drift shape'),('5.4.3',.75,'windward'),
        ('5.4.4','obstruction length','leeward'),('5.4.5','directional envelope','drift'),('5.4.6',f'{parapet} ft','parapet'),
        ('5.4.7','local peak','deck'),('5.5','2 ft','clear height threshold'),('5.5.1','current model','equipment'),
        ('6.1',f'{qh} psf','velocity pressure'),('6.1','0.18','internal pressure magnitude'),('6.2.1',f'{width} ft','pressure width'),
        ('6.2.2','corner square','uplift'),('Table 6-2',f'-{uplift} psf','corner'),('6.2.3',.9,'dead load resistance'),
        ('6.2.4','most severe overlap','all zones'),('7.1',sds,'SDS'),('7.1',R,'R'),('7.1',ie,'Ie'),('7.1',om,'overstrength'),
        ('7.2',f'{dead} psf','dead weight'),('7.2',f'{100*snowShare:g} percent','snow share'),('7.2','30 psf','snow trigger'),
        ('7.2.1','balanced only','snow mass'),('7.3',dx,'eccentricity'),('7.4',om,'collector envelope'),
        ('8.1','ASD gravity and LRFD lateral','combination basis'),('8.2','separate','live and snow'),
        ('9.1','span / 240','gravity deflection'),('9.2',f'{limits[1]} in','in-plane deflection'),('9.3','2.0','flexibility threshold'),
        ('10.1',phi,'shear'),('10.1',pull,'pull-over'),('10.1',num(e,'Omega_b ='),'bending safety'),
        ('10.2','2 gages','material'),('10.2','3 patterns','attachment'),('10.2','12 zones','layout'),
        ('10.2',f'{step} ft','module'),('10.2','14 rectangles','layout'),('10.3','36 in','sidelap spacing'),
        ('10.4','36/7','boundary and openings'),('10.4','3','sidelaps per span at boundary'),
        ('10.5','exclude framed openings','coverage'),('10.6','1.5 in','bearing'),('10.6','three spans','continuity')]:
        register(spec,clause,value,scope)
    for clause,value,scope in [('2.3','end columns','frame reaction'),('2.4',f'{bay} ft','collector extension'),
        ('3.1','unequal stiffness','torsion'),('4.1',f'{wx} kip','wind X'),('4.1',f'{wy} kip','wind Y'),
        ('4.2','half per wall','wind'),('4.3',twist,'torsion'),('5.1','bounded base shear','diaphragm'),
        ('5.3','tributary area','inertia'),('5.4',f'{dead} psf','mass'),('6.2.1',f'{limits[2]} kip','chord splice'),
        ('6.2.1',f'{limits[3]} kip','collector splice'),('6.4','catalogue stiffness','deck'),
        ('7.1','axial bars and shear panels','mesh'),('7.2','holes','openings'),('8.1','envelope','report'),
        ('8.2','axial force','chords'),('8.2.1','perimeter force','collectors'),('8.3','classification','basis')]:
        register(analysis,clause,value,scope)
    for a,wall,lo,hi,k in frames:register(analysis,'Table 3-1',f'{k} kip/in',f'{"XY"[a]} at {wall:g} bay {lo:g} to {hi:g}')
    for member,ea in zip(['joist','girder','edge'],axial):register(analysis,'Table 6-2',f'{ea:g} kip',member)
    t,wt,I,sn=shapes[g]
    for clause,value,scope in [('1.1','40 ksi','yield'),('1.2','three spans','gravity'),('Table 2-1',f'{t} in','thickness'),
        ('Table 2-1',f'{wt} psf','self weight'),('3.1','interior support','bending'),('3.3',.0069,'gravity deflection'),
        ('4.1','1.5 in','bearing'),('5.2','reference scaling','shear'),('5.3','buckling cap','shear'),
        ('5.8','screw only','heavy gage'),('Table 6-1',f'{cap[g]} lb','pull-over'),('6.3','tributary area','uplift'),
        ('6.4','SCREW-10','sidelaps'),('7.1',f'36/{n}','pattern'),('7.2','exclude supports','connector count')]:
        register(manual,clause,value,scope)
    register(one('*Snow_Case_Study*.pdf').name.split('_')[0],'6',f'{pg} psf','ground snow')
    register(one('*Owners_Basis*.docx').name.split('_')[0],'5',f'{lead} weeks','delivery')
    register(one('*Stock*.xlsx').name,'Availability',f'{available[g]} weeks',f'{g} gage')
    for clause,scope in [('3.1','model geometry'),('3.2','screen location'),('3.3','roof criteria')]:
        register(one('*Document_Transmittal*.pdf').name.split('_')[0],clause,'current issue',scope)
    for i,scope in enumerate(['installed cost','net area','support fasteners','sidelaps','indirects'],1):
        register('CP-RD-2026','Notes '+str(i),'applied',scope)
    # Record the actual catalogue row along with the analytic design method.
    table=re.search(rf'Gage {g} Support pattern.*?Table (5-\d+) Gage {g}',cat)[1]
    capacity=num(cat,rf'1.5 in bearing .*?\b{g}\b')
    gravtab=re.search(rf"7'-0. .*?\b{g} (\d+) (\d+) (\d+) (\d+) (\d+) ",cat.split('3.2 Values')[1])
    assert abs(step-6)<1e-6 and abs(float(gravtab[3])-resistance)<1
    for clause,value,scope in [
        ('1.1','29000 ksi','elastic modulus'),('Table 2-1',f'{I:g} in^4/ft','moment of inertia'),
        ('Table 2-1',f'{sn:g} in^3/ft','negative section modulus'),('3.2','1.67','ASD bending'),
        ('Table 3-1',gravtab[3]+' psf','allowable uniform total load'),('Table 4-1',f'{capacity:g} lb/ft','end bearing'),
        ('5.1','nominal shear and stiffness','diaphragm'),('5.2','480 plf','reference shear'),
        ('5.2','12 kip/in','reference stiffness'),('5.3','lesser of nominal and buckling','shear limit'),
        ('Table '+table,f'{limits[0]/phi:g} plf','nominal diaphragm shear'),
        ('Table '+table,f'{G:g} kip/in','diaphragm shear stiffness'),
        ('6.1','0.216 in','support screw head diameter'),('6.2','55 ksi','pull-over tensile strength'),
        ('Table 6-2','310 lb','sidelap screw strength')]:
        register(manual,clause,value,scope)
    for clause,value,scope in [('4.1','unreduced','deck live load'),('5.2','30 pcf','density ceiling'),
        ('5.4.1','0.43','drift height coefficient'),('5.4.2','4','untruncated width multiplier'),
        ('5.4.6','0.75','parapet drift multiplier'),('6.2.2','edge strips and corner squares','uplift zoning'),
        ('7.1','1.0','redundancy'),('8.1','D + S','gravity bending and reaction'),('8.1','D + Lr','uniform live load'),
        ('8.1','0.9D + W','net uplift'),('9.3','0.01','storey drift ratio')]:register(spec,clause,value,scope)
    register(analysis,'5.1','0.2','diaphragm lower bound coefficient')
    register(analysis,'5.1','0.4','diaphragm upper bound coefficient')
    register(analysis,'7.2','holes in shear field','framed openings')
    register(one('*Snow_Case_Study*.pdf').name.split('_')[0],'2.1','Risk Category '+risk,'ground snow reference basis')
    assert reg['Register'].max_row<=151
    delta=.0069*((max(gravity)-collateral-wt)/12)*(12*step)**4/(29500000*I)
    note=f"""# Roof deck coordination study | simulation only

{spec} Rev 2 supersedes Rev 1 per transmittal 3.3. Use the unreduced {lr:g} psf live load on the small tributary panel, excluding simultaneous snow. UFC modifications govern. The current IFC controls plan conflicts, with {locations} per A-201 Rev C and the Rev C model. The Rev B screen position is withdrawn under transmittal 3.2. Coordinates are converted from millimetres. Report discrepancies before fabrication. The preliminary seismic map is excluded in favour of the issued Risk Category III, Site D criteria. Thermal forces are excluded by agreement.

Ground snow load pg from the Risk Category {risk} site case study is {pg:g} psf before importance. Apply {imp:g} once to obtain {pf:.3f} psf balanced, density {gamma:.3f} pcf. Windward and sheltered triangular drifts are enveloped over four directions including truncated shapes. The one-zone design uses the largest local peak, conservatively extending that value everywhere. The roof equipment bears on separate framing. Service snow deflection is {delta:.3f} in against {step*12/240:.3f} in for a continuous panel. Verify short runs and bearing locally. Net corner uplift excludes suspended services.

Including {snowShare:.0%} balanced snow with {dead:g} psf dead gives {w:.3f} psf over the footprint. SDS {sds:g}, Ie {ie:g} and R {R:g} give bounded Fpx {fpx:.3f} kip. {analysis} supplies axial stiffness and point springs. Wind enters at opposite walls, inertia by tributary area. Both signs of eccentricity are checked. Cells intersecting openings are excluded from quantities and interrupted shear panels are omitted. Axial framing continues in this approximation. Additional opening reinforcement requires separate review. Z01 strips have series stiffness {G:g} kip/in. The largest support-relative deflection to mean support movement ratio is {ratio:.3f}, giving {classification}. Regularization carries a net fraction {loss:.3g} of applied force.

The stock screen rejects deliveries over {lead:g} weeks. Z01 uses {g} gage with 36/{n} and {ns} screws per span.{extra_note} {area:g} sf in {len(rects)+int(bool(strip))} rectangles. Installed estimate USD {quality[-1]:,.2f} includes indirects. For split patterns target 5% lateral reserve for discretization uncertainty. Rank candidates by peak exceedance before {priority.lower()}. Z01 governed by {key} ({zone_checks[key]:.3f}). Overall structural envelope {envelope}. Hold for review. Maximum ratios in this approximation are shown below. Any value above unity is unresolved. No release for construction.
"""
    end_demand=.4*step*max(gravity)
    note+=f"""
End reaction under the peak uniform load on three equal continuous spans is 0.4 w L = {end_demand:.2f} lb/ft against {capacity:g} lb/ft. Nominal pull-over {cap[g]:g} lb per support screw. The deck zone uses gravity, shear and uplift. Check collectors against splice capacities separately.
For diaphragm deformation and classification subtract the linear interpolation between mean displacements of opposite support lines across the span. This removes translation and rigid rotation. Wind loads enter at the two normal walls and seismic loads use tributary area. Signed eccentricities are transverse to the load. Check both the resultant and its moment before solving. Values below include the maximum relative deflection across both eccentricity signs and fractional force imbalance including the weak springs.
"""
    for case,axis,*values in lateral:
        note+=f'\n{case} relative {diagnostics[case][0]:.4f} in, imbalance {diagnostics[case][1]:.2e}.'
        note+=f'\n- {case} {axis} shear, displacement, chord and collector ratios '+', '.join(f'{u:.3f}' for u in [max(diagnostics[case][2]/limits[0],diagnostics[case][3]/strip[2] if strip else 0),*[a/b for a,b in zip(values[1:],limits[1:])]])
    with tempfile.TemporaryDirectory() as folder:
        tmp=Path(folder)
        wb.save(tmp/'deck_design.xlsx');reg.save(tmp/'constraint_register.xlsx')
        drawing.saveas(tmp/'roof_deck_plan.dxf')
        assert len(ezdxf.readfile(tmp/'roof_deck_plan.dxf').modelspace().query('LWPOLYLINE[layer=="S-DECK-ZONE"]'))==len(rects)+int(bool(strip))
        for p in tmp.glob('*.xlsx'):
            assert all(s.max_row>1 for s in openpyxl.load_workbook(p))
        items={p.name:p.read_bytes() for p in tmp.iterdir()}
        items['design_basis.md']=note
        write_package(dest,items,{'deck_design.xlsx','constraint_register.xlsx','roof_deck_plan.dxf','design_basis.md'})
    print(json.dumps(dict(files=sorted(items),area=area,rectangles=len(rects)+int(bool(strip)),cases=len(lateral),governing=key,peak_excess=quality[0],cost=quality[-1])))
