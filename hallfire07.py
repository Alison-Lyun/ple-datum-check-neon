from hallfit07 import *
def heads(img):
    (x0,x1,k),(y0,y1,j)=grid(img)
    a=img.convert("RGB")
    p=a.load()
    pts={}
    for y in range(int(y0),int(y1)):
        for x in range(int(x0),int(x1)):
            r,g,b=p[x,y]
            if r-g>45 and b<165:pts[x,y]=r-g
    ret=[]
    while pts:
        start=next(iter(pts))
        q=[start]
        weights=[]
        for x,y in q:
            weights.append(pts.pop((x,y)))
            for i in range(x-1,x+2):
                for h in range(y-1,y+2):
                    if (i,h) in pts and (i,h) not in q:q.append((i,h))
        if len(q)<12:continue
        # Separate touching overhead and low-head symbols on the same plan.
        centers=[(0,0)] if len(q)<85 else [min(q,key=lambda v:v[1]),max(q,key=lambda v:v[1])]
        for _ in range(8):
            clusters=[[] for c in centers]
            for (x,y),w in zip(q,weights):
                idx=min(range(len(centers)),key=lambda i:(centers[i][0]-x)**2+(centers[i][1]-y)**2)
                clusters[idx].append((x,y,w))
            centers=[tuple(sum(r[j]*r[2] for r in group)/sum(r[2] for r in group) for j in range(2)) for group in clusters]
        for (cx,cy),group in zip(centers,clusters):
            filled=sum((x-cx)**2+(y-cy)**2<=2.8**2 for x,y,w in group)>20
            ret.append([round((cx+.5-x0)/k),round((y1-cy-.5)/j),filled])
    return sorted(ret,key=lambda x:x[1])
