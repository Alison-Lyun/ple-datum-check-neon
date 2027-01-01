# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Small drawing vocabulary recognizer and quantity expansion for keyed notes."""
from functools import lru_cache
@lru_cache(None)
def lettering(word):
    import pymupdf as pdf
    with pdf.open() as d:
        p=d.new_page(width=1500,height=100)
        p.insert_text((8,75),word,fontsize=52,fontname='helv')
        im=p.get_pixmap(colorspace=pdf.csGRAY)
        return trim(np.array(Image.frombytes('L',(im.width,im.height),im.samples))<128)

def read_word(a,options):
    a=trim(a)
    def error(word):
        b=lettering(word)
        if abs((b.shape[1]/b.shape[0])/(a.shape[1]/a.shape[0])-1)>.2:return 1
        r=np.asarray(Image.fromarray(b.astype('uint8')*255).resize(a.shape[::-1],Image.Resampling.LANCZOS))>115
        return (a!=r).mean()
    score,word=min((error(w),w) for w in options)
    return word.rstrip('.') if score<.24 else ''

def notes_on(path):
    a=raster(path)
    # Find the right notes panel by its tall rules. Ignore title block.
    bars=spans(a[:len(a)//4].mean(0)>.45)
    bars=[(l,r) for l,r in bars if l>a.shape[1]*.6]
    if len(bars)<3:return ''
    region=a[:len(a)//2,bars[-3][1]+2:bars[-2][0]-2]
    vocab='PROVIDE ONE VISIBLE NOTIFICATION APPLIANCE EACH STRUCTURAL COLUMN BAY NORTH SOUTH WEATHER-RESISTANT RECEPTACLE CRAH FLOOR BOX PDU. EXIT DOOR. SHOWN. NOT'.split()
    text=[]
    for l,r in spans(region.any(1)):
        if r-l<10 or r-l>40:continue
        row=region[l:r]
        for i,j in spans(nd.binary_closing(row.any(0),np.ones(max(3,round((r-l)*.37))))):
            if j-i<20:continue
            word=read_word(row[:,i:j],vocab)
            if word:text.append(word)
    return ' '.join(text)

def plan_inventory(p):
    with Image.open(p) as im:
        a=np.array(im.crop((0,0,int(.68*im.width),int(.86*im.height))).convert('RGB'),dtype=np.int16)[::4,::4]
    r,g,b=a.transpose(2,0,1)
    def centres(mask,lo,hi):
        out=[]
        for y,x in nd.find_objects(nd.label(nd.maximum_filter(mask,5))[0]):
            w,h=x.stop-x.start,y.stop-y.start
            if min(w,h)>10 and lo<w/h<hi and mask[y,x].mean()>.30:
                out.append((2*(x.start+x.stop),2*(y.start+y.stop)))
        return out
    # Screened warm PDU blocks, horizontal teal cooling units, grey columns.
    return (centres((r>245)&(r-g>7)&(g-b>7),.72,1.22),
            centres((r>225)&(g-r>=7)&(g>b)&(b>r),1.3,2.2),
            centres((r>165)&(r<190)&(b>g)&(g>r)&(b-r<15),.8,1.25))

def exits(arch):
    a=raster(arch)
    # Look for the right-hand egress column, using the YES/NO body cells.
    bars=[(l,r) for l,r in spans(a[int(.86*len(a)):int(.915*len(a))].mean(0)>.70) if l>.65*a.shape[1]]
    result=[]
    for (_,left),(right,_) in zip(bars,bars[1:]):
        if right-left<80:continue
        col=a[int(.8*len(a)):,left+(right-left)//4:right-(right-left)//4]
        cells=[]
        for l,r in spans(col.any(1)):
            row=col[l:r]
            if r-l<10 or r-l>40 or row.any(0).sum()>100:continue
            cells.append(read_word(row,['YES','NO']))
        group=[s for s in cells if s]
        if len(group)>len(result):result=group
    return result

def implied(root,marks,obs,readers):
    plans=[p for p in obs if 'enlarged' not in p.stem.lower()]
    arch=next(iter(root.rglob('*partition*plan*.png')),None)
    if not arch or arch.is_symlink() or not plans:return []
    key={p:notes_on(p) for p in plans}
    inv={p:plan_inventory(p) for p in plans}
    power=[p for p in plans if 'power' in p.stem.lower()]
    pdus,units,cols=plan_inventory(arch)
    result=[]
    home=readers.get(arch,lambda x,y:'UNRESOLVED')
    nx,ny=map(len,grid_axes(arch))
    def add(p,pattern,n,c,bays=None):
        choices=[k for k,row in marks.items() if re.search(pattern,row[1],re.I)]
        if n>0 and len(choices)==1:result.append((p,choices[0],n,c,bays or ['UNRESOLVED']*n))
    equipment=next(root.rglob('*equipment_plan*.png'),None)
    if equipment:
        extra=registered_plant(equipment,arch)
        if len(extra)>len(units):units=extra
    for word,idx,total,pattern,c in [('CRAH',1,len(units),'WEATHER-RESISTANT','DRY-STUD'),('PDU',0,len(pdus),'BOX,.*FLOOR','ACCESS-FLOOR')]:
        views=[p for p in power if 'PROVIDE ONE' in key[p] and word in key[p] and 'NOT SHOWN' in key[p]]
        # Associate each plant item once in the parent drawings by shared grid and quadrant.
        if len(views)==4 and all(hasattr(readers.get(p),'owned') for p in views):
            groups=defaultdict(list)
            for x,y in [pdus,units][idx]:
                bay=home(x,y)
                match=[p for p in views if bay in readers[p].owned]
                if len(match)!=1:break
                groups[match[0]].append(bay)
            if sum(map(len,groups.values()))==total:
                for p,bays in groups.items():add(p,pattern,len(bays),c,bays)
                continue
        remaining=total
        for p in views:
            qty=min(remaining,len(inv[p][idx]))
            add(p,pattern,qty,c)
            remaining-=qty
        # Parent views may clip an equipment footprint at a match line.
        # Allocate residuals to the least represented partial view, subject to review.
        hosts=[p for p in views if inv[p][idx]]
        if remaining and hosts:add(min(hosts,key=lambda p:len(inv[p][idx])),pattern,remaining,c)
    for p in plans:
        t=key[p]
        if 'fire' not in p.stem.lower() or 'VISIBLE NOTIFICATION' not in t or 'NOT SHOWN' not in t:continue
        pattern=r'NOTIFICATION, VISIBLE'
        if 'COLUMN BAY' in t and cols:
            lines=spans(nd.maximum_filter1d(np.bincount([x for x,y in cols]),15)>0)
            bays=[chr(65+i)+str(j) for w,j in [('NORTH',ny+1),('SOUTH',1)] if w in t for i in range(len(lines)+1)]
            add(p,pattern,len(bays),'DRY-MASONRY',bays)
        if 'EXIT DOOR' in t:
            doors=door_points(arch)
            if doors:
                for x,y,wall in doors:add(p,pattern,1,wall,[home(x,y)])
            else:add(p,pattern,exits(arch).count('YES'),'DRY-STUD')
    return result

def grid_axes(p):
    with Image.open(p) as im:
        a=np.asarray(im.crop((0,0,int(.68*im.width),int(.86*im.height))).convert('RGB'))
    grey=(a[:,:,0]==154)&(a[:,:,1]==163)&(a[:,:,2]==178)
    def lines(v):
        result=[]
        for i,j in spans(v.sum(0)>a.shape[1]*.045):
            if j-i>7:continue
            arr=np.flatnonzero(v[:,i:j].any(1))
            result.append(((i+j)//2,int(arr.min()),int(arr.max())))
        return result
    return lines(grey),lines(grey.T)

def bay_readers(arch,obs):
    vx,hy=grid_axes(arch)
    if not vx or not hy:return {}
    readers={}
    def label(i,j):
        return chr(65+i)+str(j+1)
    readers[arch]=lambda x,y:label(sum(x>t for t,_,_ in vx),sum(y<t for t,_,_ in hy))
    details=[]
    for p in sorted(obs):
        xx,yy=grid_axes(p)
        if 'enlarged' in p.stem.lower():
            a=raster(p)
            for top,bot in [(.034,.395),(.5,.86)]:
                bars=spans(a[int(len(a)*top):int(len(a)*bot),:int(.68*a.shape[1])].mean(0)>.68)
                # Paired perimeter lines bracket each detail. The outer line of
                # one side may coincide with a cut plane.
                pairs=[(r+b)//2 for (l,r),(b,e) in zip(bars,bars[1:]) if .007<(b-r)/a.shape[1]<.009]
                if not pairs:continue
                rows=[(y,l,r) for y,l,r in yy if top<y/len(a)<bot]
                details.append((p,top*len(a),bot*len(a),pairs,rows))
            continue
        if not xx or not yy:continue
        # Compare column extensions past first and last grid line to identify
        # which end of the drawing has the outer bay.
        west=xx[0][0]-min(l for y,l,r in yy)>max(r for y,l,r in yy)-xx[-1][0]
        south=max(r for x,l,r in xx)-yy[-1][0]>yy[0][0]-min(l for x,l,r in xx)
        dx=0 if west else len(vx)-len(xx)
        dy=0 if south else len(hy)-len(yy)
        readers[p]=lambda x,y,xx=xx,yy=yy,dx=dx,dy=dy:label(dx+sum(x>t for t,_,_ in xx),dy+sum(y<t for t,_,_ in yy))
        if len(xx)>1 and len(yy)>1:
            sx=(vx[dx+len(xx)-1][0]-vx[dx][0])/(xx[-1][0]-xx[0][0])
            iy=len(hy)-len(yy)-dy
            sy=(hy[iy+len(yy)-1][0]-hy[iy][0])/(yy[-1][0]-yy[0][0])
            if abs(sx-sy)<.02:
                readers[p].to_plan=lambda x,y,sx=sx,sy=sy,xx=xx,yy=yy,dx=dx,iy=iy:(vx[dx][0]+sx*(x-xx[0][0]),hy[iy][0]+sy*(y-yy[0][0]))
        if len(xx)*2==len(vx)+1 and len(yy)*2==len(hy)+1:
            readers[p].owned={label(i,j) for i in range(len(vx)+1) for j in range(len(hy)+1)
                             if (i<len(xx))==west and (j<len(yy))==south}
    # Narrow strips are at the entry, broad strips at the equipment gallery.
    # Within a strip set, count horizontal axes passed moving north.
    groups=defaultdict(list)
    for p,lo,hi,bars,rows in details:
        for x in bars:
            near=[(yy,l,r) for yy,l,r in rows if min(abs(x-l),abs(x-r))<.05*a.shape[1]]
            groups['west' if len(bars)>=3 or x<.2*a.shape[1] else 'east'].append((p,lo,hi,x,near))
    slots=defaultdict(list)
    projected=defaultdict(list)
    outer=[line for line in wall_lines(arch) if line[0]==1]
    if len(outer)!=2:return readers
    edge=[min(r[2] for r in outer),max(r[3] for r in outer)]
    # 1:20 detail over 1:75 overall. Project the strips by fitting
    # their relative vertical origins against the repeated grid lines.
    zoom=75/20

    for side,views in groups.items():
        if sum(len(t[-1]) for t in views)!=len(hy):continue
        anchors=[(i,line[0]-lo) for i,(_,lo,_,_,rows) in enumerate(views) for line in rows]
        if len(anchors)<2:continue
        stride,origin=np.polyfit([i for i,t in anchors],[t-zoom*h[0] for (_,t),h in zip(anchors,reversed(hy))],1)
        if stride<=0:continue
        passed=0
        for number,(p,lo,hi,x,rows) in enumerate(views):
            projected[p].append((lo,hi,x,side,origin+stride*number))
            slots[p].append((lo,hi,x+(.05 if side=="west" else -.12)*a.shape[1],0 if side=='west' else len(vx),passed,rows))
            passed+=len(rows)
    def detail(p,x,y):
        options=[t for t in slots[p] if t[0]<=y<=t[1]]
        if not options:return 'UNRESOLVED'
        _,_,_,i,j,rows=min(options,key=lambda t:abs(x-t[2]))
        return label(i,j+sum(y<v for v,l,r in rows))
    def world(p,x,y):
        hits=[t for t in projected[p] if t[0]<=y<=t[1] and ((t[3]=='west' and x>=t[2]) or (t[3]=='east' and x<=t[2]))]
        if not hits:return
        lo,_,ref,side,origin=min(hits,key=lambda t:abs(t[2]-x))
        return edge[int(side=='east')]+(x-ref)/zoom,(y-lo-origin)/zoom
    for p in slots:
        readers[p]=lambda x,y,p=p:detail(p,x,y)
        readers[p].to_plan=lambda x,y,p=p:world(p,x,y)
    return readers

def door_points(p):
    a=raster(p)
    flags=exits(p)
    lines=wall_lines(p)
    edges=[r for r in lines if r[0]==1 and 'MASONRY' in r[4]]
    if len(edges)!=2 or len(flags)>9:return []
    x0=min(r[2] for r in edges)
    x1=max(r[3] for r in edges)
    y0,y1=sorted(int(r[1]) for r in edges)
    found={}
    for x,kind in [(x0,'DRY-STUD'),(x1,'DRY-STUD')]+[(int(t),k) for ax,t,lo,hi,k in lines if ax==0]:
        for y in range(y0+25,y1-25):
            if a[y,x-75:x+75].sum()<4:continue
            b=a[y:y+19,x-75:x+75]
            z=spans(b.any(0))
            for i in range(len(z)-3):
                widths=[v-u for u,v in z[i:i+4]]
                if not all(abs(k-j)<=1 for k,j in zip(widths,[16,7,13,13])):continue
                c=b[:,slice(*z[i+3])]
                if c.any(1).sum()<18:continue
                key=read_word(c,[str(j+1) for j in range(len(flags))])
                if not key and c.sum(0).max()>=18 and c[-3:].sum(1).max()>=11 and c[6:15].mean()<.25:key="1"
                if key and flags[int(key)-1]=='YES':
                    found[key]=(x,y+9,kind)
    return list(found.values()) if len(found)==flags.count('YES') else []
def plant_centres(p):
    with Image.open(p) as im:
        a=np.asarray(im.crop((0,0,int(.68*im.width),int(.85*im.height))).convert('RGB'))
    r,g,b=a.transpose(2,0,1)
    hatch=(r==29)&(g==76)&(b==64)
    out=[]
    for y,x in nd.find_objects(nd.label(nd.maximum_filter(hatch,7))[0]):
        if min(y.stop-y.start,x.stop-x.start)<40 or hatch[y,x].mean()<.06:continue
        out.append(((x.start+x.stop)//2,(y.start+y.stop)//2))
    return out

def registered_plant(p,arch):
    """Fit equipment-plan axes to partition axes and exclude out-of-plan sections."""
    xx,yy=grid_axes(p)
    vx,hy=grid_axes(arch)
    if len(xx)!=len(vx) or len(xx)<2 or len(yy)<2 or len(yy)>len(hy):return []
    scale=(vx[-1][0]-vx[0][0])/(xx[-1][0]-xx[0][0])
    if abs((yy[-1][0]-yy[0][0])*scale-(hy[-1][0]-hy[-len(yy)][0]))>10:return []
    out=[]
    for x,y in plant_centres(p):
        if min(l for _,l,r in yy)<x<max(r for _,l,r in yy) and min(l for _,l,r in xx)<y<max(r for _,l,r in xx):
            out.append((vx[0][0]+scale*(x-xx[0][0]),hy[-1][0]+scale*(y-yy[-1][0])))
    return out

def aprons(arch):
    a=raster(arch)
    lbl,count=nd.label(a[:int(.75*len(a)),:int(.68*a.shape[1])])
    pts=np.zeros(lbl.shape,dtype=bool)
    for y,x in nd.find_objects(lbl):
        if 3<=x.stop-x.start<=6 and 3<=y.stop-y.start<=6 and a[y,x].sum()>=8:pts[(y.start+y.stop)//2,(x.start+x.stop)//2]=True
    found=[]
    for y,x in nd.find_objects(nd.label(nd.maximum_filter(pts,16))[0]):
        if pts[y,x].sum()>45:found.append((x.start,y.start,x.stop,y.stop))
    return found

def close_note_gaps(boxes):
    # Stipple is masked behind text. Join strips only across a short
    # knockout where the left AND right limits of the hatch agree.
    out=[]
    for l,t,r,b in sorted(boxes,key=lambda z:z[1]):
        for i,(x0,y0,x1,y1) in enumerate(out):
            if max(abs(l-x0),abs(r-x1))<10 and 0<=t-y1<.8*(r-l):
                out[i]=(min(l,x0),y0,max(r,x1),b)
                break
        else:out.append((l,t,r,b))
    return out
