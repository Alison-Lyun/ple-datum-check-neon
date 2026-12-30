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
