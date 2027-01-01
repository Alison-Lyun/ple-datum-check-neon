# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Find legend symbols fused to dimension lines and walls."""
def overlaps(path,templates,hits):
    a=raster(path)
    proposals=[]
    for k,m in templates.items():
        h,w=m.shape
        # Search by multiple interior pixels, including negative space. Keep
        # background tests near the centre so wall strokes can cross the rim.
        y,x=np.where(nd.binary_erosion(m))
        if len(y)<8:continue
        dy,dx=np.where(nd.binary_erosion(~m,iterations=2))
        keep=(abs(dy-h/2)<h*.31)&(abs(dx-w/2)<w*.31)
        if keep.sum()<6:continue
        iy,ix=dy[keep],dx[keep]
        sample=lambda n:np.linspace(0,n-1,min(n,9),dtype=int)
        def shift(u,v):return a[u:a.shape[0]-h+u+1,v:a.shape[1]-w+v+1]
        mask=shift(y[0],x[0]).copy()
        for i in sample(len(y))[1:]:mask &= shift(y[i],x[i])
        for i in sample(len(iy)):mask &= ~shift(iy[i],ix[i])
        ys,xs=np.nonzero(mask)
        if len(xs)>12000:continue
        for i,j in zip(ys,xs):
            u,v=int(j+w//2),int(i+h//2)
            if any(abs(u-b)<10 and abs(v-c)<10 for _,b,c,_ in hits):continue
            crop=a[i:i+h,j:j+w]
            missed=np.count_nonzero(m&~crop)/m.sum()
            extra=np.count_nonzero(crop&~m)/m.sum()
            if missed<.15 and extra<.42:
                proposals.append((float(missed+extra*.55),k,u,v))
    for err,k,x,y in sorted(proposals):
        if err>.22:continue
        if not any(abs(x-u)<15 and abs(y-v)<15 for _,u,v,_ in hits):
            hits.append((k,x,y,round(err,3)))

def audit_icons(path,templates,marks,hits):
    """Separate inner glyphs from common frames and recover occluded broken circles."""
    a=raster(path)
    warnings=[]
    for k,m in templates.items():
        h,w=m.shape
        if 'FLOOR' in marks[k][1] and 'BOX' in marks[k][1] and min(m[0].mean(),m[-1].mean())>.9:
            # A diamond and a circle inscribed in the same frame have different corner radii.
            edge=max(2,round(.17*w))
            def profile(z):
                yy,xx=np.where(z[edge:-edge,edge:-edge])
                if not len(xx):return 0
                x=abs(xx-np.mean(xx));y=abs(yy-np.mean(yy))
                return np.percentile(x+y,94)/np.percentile(np.maximum(x,y),98)
            for row in list(hits):
                key,x,y,_=row
                if key!=k:continue
                crop=a[y-h//2:y-h//2+h,x-w//2:x-w//2+w]
                if profile(crop)<profile(m)*.91:
                    hits.remove(row)
                    warnings.append(f'C3 unresolved: {path.stem} pixel ({x},{y}), diamond inside a square differs from the scheduled circular inset. Excluded.')
        if nd.label(m,np.ones((3,3)))[1]<8 or m[h//2].mean()<.6:continue
        proto=nd.maximum_filter(m,5)
        mask=nd.minimum_filter(a,(2,round(w*.63)))
        for yy,xx in nd.find_objects(nd.label(mask)[0]):
            if xx.stop-xx.start>w or yy.stop-yy.start>h*.25:continue
            x,y=(xx.start+xx.stop)//2,(yy.start+yy.stop)//2
            if any(abs(u-x)<w*.5 and abs(v-y)<h*.5 for _,u,v,_ in hits):continue
            z=a[y-h//2:y-h//2+h,x-w//2:x-w//2+w]
            if z.shape!=m.shape or not .78*m.sum()<=z.sum()<=1.45*m.sum():continue
            outline=nd.maximum_filter(z,5)
            score=np.count_nonzero(outline!=proto)/(outline.sum()+proto.sum())
            if score<.085:hits.append((k,x,y,round(float(score),3)))
    return warnings
