from hallgeom07 import *
def survey(sheets):
    schedule=sheets['A-601']
    mechanical=sheets['M-101']
    electric=sheets['E-101']
    slab,height,roof=settings(sheets['A-602'])
    room,cool,cols,entry=readplan(mechanical)
    (x0,x1,k),(y0,y1,j)=grid(electric)
    power=sorted((round((y1-y)/j),round((x-x0)/k)) for x,y,w,h in blocks(electric,'f6ddc4'))
    snap=lambda x,n=50:n*round(x/n)
    cabinets=[]
    units=[]
    rr=[]
    doors=[]
    panels=[]
    pdus=[]
    xs=[]
    for row,x,y,n,p in runs(schedule):
        a,b=p[:p.index('CA')],p[p.index('CA')+1:]
        cx=sorted(x for yy,x,w,h in cool if abs(yy-y-600)<200)
        left=[u+v/2 for t,u,v in chain(a,x) if t=='CU']
        right=[u+v/2 for t,u,v in chain(b,0) if t=='CU']
        assert len(cx)==len(left)+len(right)
        assert all(abs(i-j)<40 for i,j in zip(cx,left))
        xs.extend(i-j for i,j in zip(cx[len(left):],right))
    aisle=snap(median(xs),600)
    assert max(abs(t-aisle) for t in xs)<40
    for idx,((row,x,y,n,p),(py,px),(c,ts)) in enumerate(zip(runs(schedule),power,rows(schedule),strict=True)):
        assert n==int(choose(c[2],[str(i) for i in range(10,50)]))
        depth=int(choose(c[6],[str(i) for i in [900,1000,1070,1100,1200,1250,1300] if abs(i/2+y-median(yy for yy,xx,w,h in cool if abs(yy-y-600)<200))<29]))
        high=int(choose(c[8],[str(i) for i in range(1800,2401,50)]))
        front='N' if py>y+depth/2 else 'S'
        assert abs(py-(y+depth-813/2 if front=='N' else y+813/2))<55
        pdus.append((px-381,y+depth-813 if front=='N' else y,front,row))
        a,b=p[:p.index('CA')],p[p.index('CA')+1:]
        ucount=rcount=0
        for side,origin in ((a,x),(b,aisle)):
            for t,u,v in chain(side,origin):
                if t=='CU':
                    ucount+=1
                    units.append((f'CRAH-{row}{ucount:02}',u,y,v,depth,high,front,row))
                elif t[0] in 'CN':
                    rcount+=1
                    cabinets.append((f'RACK-{row}{rcount:02}',u,y,v,depth,high,front,row,t))
            if side is a:west=u+v
        rr.append((row,x,y,depth,front,west,u+v))
    for y,x,w,h in cool:
        if w>20:units.append((f'CRAH-{1+sum(r[-1]=="Wall" for r in units):02}',snap(x-600,600),snap(y-450,600),1200,900,high,'N','Wall'))
    for a,b in zip(rr,rr[1:]):
        if a[4]!='N' or b[4]!='S':continue
        inner=a[2]+a[3]
        clear=b[2]-inner
        assert 0<roof-clear<450
        for left,right in [(max(a[1],b[1]),min(a[5],b[5])),(aisle,min(a[-1],b[-1]))]:
            intervals=[(left,right)]
            for yy,xx,w,h in cols:
                if yy+300<=inner-(roof-clear)/2 or yy-300>=inner+clear+(roof-clear)/2:continue
                near,far=snap(xx)-310,snap(xx)+310
                intervals=[(u,v) for start,stop in intervals for u,v in [(start,min(stop,near)),(max(start,far),stop)] if v-u>120]
            for start,stop in intervals:
                panels.append((start,inner-(roof-clear)/2,stop-start,roof,high))
            if intervals:
                for q in (intervals[0][0],intervals[-1][1]-60):
                    doors.append((q,inner,60,clear,high))
    posts=[(snap(x),snap(y)) for y,x,w,h in cols]
    fire=heads(sheets['F-101'])
    # Raster of the tile grid defines rectangular extents and returns in the room.
    (mx,mr,s),(my,mb,t)=grid(mechanical)
    mask=mechanical.convert('RGB')
    def edge(y):
        line=[i for i in range(round(mx),round(mr)+2) if mask.getpixel((i,round(y)))==(216,220,225)]
        return snap((max(line)-mx)/s,600) if line else 0
    levels=[]
    for y in range(600,room[1],600):
        values=[edge(mb-y*t+i) for i in range(-2,2)]
        levels.append((y,max(values)))
    cut=room
    for y,w in levels:
        if room[0]*.4<w<room[0]-1200 and sum(v==w for l,v in levels if l>=y)>=3:
            cut=(w,y-600)
            break
    return dict(room=room,cut=cut,floor=slab,ceiling=height,rows=rr,racks=cabinets,crah=units,pdu=pdus,panels=panels,doors=doors,columns=posts,heads=fire,entry=snap(entry[0][0],50))
