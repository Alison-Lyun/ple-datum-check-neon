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

def implied(root,marks,obs):
    plans=[p for p in obs if 'enlarged' not in p.stem.lower()]
    arch=next(iter(root.rglob('*partition*plan*.png')),None)
    if not arch or arch.is_symlink() or not plans:return []
    key={p:notes_on(p) for p in plans}
    inv={p:plan_inventory(p) for p in plans}
    power=[p for p in plans if 'power' in p.stem.lower()]
    pdus,units,cols=plan_inventory(arch)
    result=[]
    def add(p,pattern,n,c):
        choices=[k for k,row in marks.items() if re.search(pattern,row[1],re.I)]
        if n>0 and len(choices)==1:result.append((p,choices[0],n,c))
    for word,idx,total,pattern,c in [('CRAH',1,len(units),'WEATHER-RESISTANT','DAMP'),('PDU',0,len(pdus),'BOX,.*FLOOR','ACCESS-FLOOR')]:
        views=[p for p in power if 'PROVIDE ONE' in key[p] and word in key[p] and 'NOT SHOWN' in key[p]]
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
            add(p,pattern,(len(lines)+1)*sum(w in t for w in ['NORTH','SOUTH']),'DRY-MASONRY')
        if 'EXIT DOOR' in t:add(p,pattern,exits(arch).count('YES'),'DRY-STUD')
    return result
