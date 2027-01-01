# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Build a quantity schedule for each transport alternative."""
def chambers(line,z,ranges,terminal):
    def allowed(s):
        p=line.interpolate(s)
        return (z['PAVEMENT'].distance(p)>=50 and z['FUELING'].distance(p)>=200 and z['TREE'].distance(p)>6 and z['PIPE'].distance(p)>8 and all(not a<=s<=b for a,b,m in ranges if m!='CE'))
    nodes=[0]+[i for i in range(40,int(line.length)-30,5) if allowed(i)]+[line.length]
    costs={0:(0,[])}
    turns=[line.project(Point(p)) for p in list(line.coords)[1:-1]]
    for j,x in enumerate(nodes[1:],1):
        options=[]
        for y in nodes[:j]:
            gap=x-y
            if gap<30:continue
            n=sum(y<t<x for t in turns)
            penalty=10000*max(0,gap-(200 if x==line.length and terminal else 595))
            options.append((costs[y][0]+penalty+500+gap**2/450+n*n*230,costs[y][1]+[x]))
        costs[x]=min(options)
    return costs[line.length][1][:-1]

def takeoff(typ,line,sections,cab,ground,z,mhs,hdd,jack,ohspan):
    size,n,trade,amp,d,w,current,diam=cab
    items=Counter()
    subs=Counter()
    L=line.length
    bends=len(line.coords)-2
    def add(q,*codes):
        for code in codes:items[code]+=q
    if typ in ('RMC','EMT','TRAY-LD','TRAY-EN'):
        if typ.startswith('TRAY'):
            add(L,'TRAY-24','TRAY-24-SB' if typ=='TRAY-EN' else 'TRAY-24-LD','TRAY-BOND','BOND-2')
            if typ=='TRAY-EN':add(L,'TRAY-COV','TRAY-COV-24')
            add(14*n,'RMC-5','RGS-5')
            add(2*n,'FIRE-SLV','FIRE-SLV-4')
        elif typ=='RMC':add(n*(L+14),'RMC-5','RGS-'+str(trade))
        else:add(n*(L+14),'EMT-4','EMT-4IN')
        if typ!='EMT':add((2+(0 if typ.startswith('TRAY') else bends))*n,'ELBOW-5','ELBOW-RGS5')
        if not typ.startswith('TRAY'):add(2*n,'FIRE-RMC','FIRESTOP-RMC5')
        add(math.ceil(L/40)+math.ceil(L/80),'SEISMIC','SEISMIC-BR')
        add(n*(L+34),'PULL-IN')
        add(3*n*(L+34),'CBL-'+size)
        add(6*n,'TERM-IN','TERM-KIT')
        return items,subs,[]
    spans=[]
    if typ=='OH':
        start,stop=ohspan
        length=stop-start
        count=math.ceil(length/280)+1
        add(count,'POLE-SET','POLE-HOLE')
        add(2,'GUY','GUY-ASSY','RISER','RISER-ASSY')
        add(count+2,'XARM','XARM-ASSY')
        add(3*length*1.015,'STRING','ACSR-1/0')
        highway=substring(line,start,stop).intersects(z['NO-CUT'])
        add(count,'POLE-50' if highway else 'POLE-45')
        sections=[(0,start,'CE'),(start,stop,'OH'),(stop,L,'CE')]
    if typ=='HDD':sections=[(0,L,'HDD')]
    rows=1
    cols=n+math.ceil(n/2)
    if cols>=4 and cols%2==0:rows,cols=2,cols//2
    ducts=rows*cols
    db=oh=0
    for a,b,method in sections:
        length=b-a
        path=substring(line,a,b)
        pave=path.intersection(z['PAVEMENT']).length
        depth=36
        reinforced='N'
        duct=trade
        deep=0
        if method=='OH':
            oh+=length
            spans.append((a,b,method,None,None,None,None,None,'N','','none',0,'N'))
            continue
        if method=='HDD':
            depth=120
            duct=6
            bores=math.ceil(ducts/2)
            subs['SUB-HDD']+=max(hdd[4],length*hdd[bores-1]*1.15+hdd[3])
        elif method in ('JB','JS'):
            depth=48
            subs['SUB-'+method]+=jack[2]+(jack[0]+(ducts-1)*jack[1])*length if method=='JB' else jack[5]+(jack[3]+ducts*jack[4])*length
            add(length*ducts,'RGS-'+str(trade))
        else:
            method={'UEDB':'UE','DBC':'DB'}.get(typ,'CE')
            od=5.563 if trade==5 else 6.625
            enc=method=='CE'
            width=(cols*(od+3)-3+6*enc)/12
            height=(rows*(od+3)-3+6*enc)/12
            if enc:depth=crossing_cover(path,z,height*12)
            bottom=width+1
            sand=0
            if method=='DB':
                db+=length
                bottom=8/12
                height=2.155*d/12
                width=0
                add(length,'EX-TRCH')
                sand=bottom*(height+.5)
            else:
                add(length*ducts,'DUCT-'+method,('EB20-' if enc else 'SCH40-')+str(trade))
                add(ducts*(math.floor(length/5)+1),'SPACER')
                add(length,'GND-DB','GND-4/0')
                if enc:
                    add((width*height-ducts*math.pi/4*(od/12)**2)*length/27,'CONC-PL','CONC-3000')
                    if pave>0:
                        reinforced='Y'
                        add((4 if width<=2.5 else 6)*.668*length+.376*(2*(width+height)-1)*(math.floor(length/3)+1),'REBAR','REBAR-4')
                else:sand=bottom*(height+.75)-width*height
            deep=depth/12+height+.25
            if method!='DB':add(deep*bottom*length/27,'EX-MACH')
            add(length,'TAPE','TAPE-DET')
            add((bottom*deep-width*height-sand)*length/27,'BF-COMP')
            add(sand*length/27,'SAND-BED','SAND')
            add(pave*(bottom+2)/9,'PAVE-CUT','ASPHALT')
            if deep>=5:add(length,'TBOX')
        count=max(1,math.ceil(path.length/10))
        samples=[ground(path.interpolate(i/count,normalized=True).coords[0],deep) for i in range(count+1)]
        soil=max(t for t,w in samples)
        wet=any(w for t,w in samples)
        if wet:add(length,'DEWATER')
        spans.append((a,b,method,depth,rows,cols,duct,ducts-n,reinforced,soil,'box' if deep>=5 else 'none',0,'Y' if wet else 'N'))
    for s in mhs:
        x,y=11.33,13.33
        add(1,'MH-SET','MH-PRECAST')
        add(x*y*8/27,'EX-MACH')
        add(x*y*.5/27,'MH-BASE','ROCK-BASE')
        add((x*y*7.5-7.33*9.33*7.33)/27,'BF-COMP')
        add(20,'TBOX')
        if ground(line.interpolate(s).coords[0],8)[1]:add(25,'DEWATER')
        add(36*n,'FIREPROOF','FIRETAPE')
    length=n*(L-oh+6*len(mhs)+36+80*(typ=='OH'))
    add(3*length,'CBL-'+size)
    add(db*n,'DBC-LAY')
    add(length-db*n,'PULL-MV-L' if '/' not in size else 'PULL-MV')
    add(6*n,'TERM-MV','TERM-KIT')
    return items,subs,spans

def cost_lines(items,subs,units):
    for code,qty in items.items():
        if qty<=0:continue
        unit,h,l,e,m=units[code]
        yield [code,qty,unit,qty*h,qty*h*l,qty*h*e,qty*m,0]
    for code,cost in subs.items():yield [code,1,'LS',0,0,0,0,cost]
