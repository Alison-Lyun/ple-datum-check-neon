# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Bilinear quadrilateral diaphragm. Use ft, kip and displacement in feet internally."""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu
from matplotlib.path import Path as Polygon
from collections import defaultdict
def mesh(step,outline,holes,zones,G,ea):
    X,Y=np.max(outline,axis=0)
    pts=np.array([(x,y) for y in np.arange(step/2,Y,step) for x in np.arange(step/2,X,step)])
    valid=Polygon(outline).contains_points(pts)
    for h in holes:valid &= ~Polygon(h).contains_points(pts)
    pts=pts[valid]
    zone=np.full(len(pts),'',dtype='U40')
    for key,poly in zones.items():zone[Polygon(poly).contains_points(pts)]=key
    assert all(zone)
    nodes,inv=np.unique((pts[:,None,:]+step/2*np.array([[-1,-1],[1,-1],[1,1],[-1,1]])).reshape(-1,2),axis=0,return_inverse=True)
    cells=inv.reshape(-1,4);dofs=(cells[:,:,None]*2+[0,1]).reshape(-1,8)
    N=len(nodes)
    def strain(u,v):
        du=np.array([v-1,1-v,1+v,-1-v])/(2*step)
        dv=np.array([u-1,-1-u,1+u,1-u])/(2*step)
        b=np.zeros((3,8))
        b[0,::2]=b[2,1::2]=du;b[1,1::2]=b[2,::2]=dv
        return b
    B=np.stack([strain(u,v) for u in (-1/3**.5,1/3**.5) for v in (-1/3**.5,1/3**.5)])
    unit=np.einsum('pci,pcj->cij',B,B)*(step/2)**2
    shear=np.array([12*G[z] for z in zone])
    matrices=unit[0]*ea[0]+unit[1]*ea[1]+shear[:,None,None]*unit[2]
    rows=[np.repeat(dofs,8,axis=1).ravel()];cols=[np.tile(dofs,(1,8)).ravel()];data=[matrices.ravel()]
    return pts,zone,nodes,cells,dofs,N,strain,shear,rows,cols,data
def solve_field(step,outline,holes,zones,G,ea,lines,bars,E,piers,loads,twists):
    pts,zone,nodes,cells,dofs,N,strain,shear,rows,cols,data=mesh(step,outline,holes,zones,G,ea)
    M=len(twists)
    F=np.zeros((2*N,M));edges={};stations={};barsets={}
    for name,(p,q) in lines.items():
        a=int(p[0]==q[0]);u=1-a
        low,high=sorted([p[a],q[a]])
        def on(coords,tol):
            return np.flatnonzero((abs(coords[:,u]-p[u])<=tol)&(coords[:,a]>=low)&(coords[:,a]<=high))
        ids=on(nodes,.00001);ids=ids[nodes[ids,a].argsort()]
        assert len(ids)>=2 and np.allclose(np.diff(nodes[ids,a]),step)
        if name in bars:
            ka=bars[name]*E/step
            i=2*ids[:-1]+a;j=2*ids[1:]+a
            rows.append(np.r_[i,j,i,j]);cols.append(np.r_[i,j,j,i]);data.append(np.repeat([ka,ka,-ka,-ka],len(i)))
            barsets[name]=(i,j,ka)
        if name not in loads:continue
        edges[name]=(ids,a,nodes[ids,a])
        near=on(pts,step*.501)
        for f in [.25,.5,.75]:
            stations[name,f]=near[np.argmin(abs(pts[near,a]-(low+f*(high-low))))]
        for start,end,w in loads[name]:
            left=nodes[ids[:-1],a];l=np.maximum(left,start);r=np.minimum(left+step,end)
            length=np.maximum(0,r-l);t=((l+r)*.5-left)/step
            F[2*ids[:-1]+u]+=np.outer((1-t)*length,w)
            F[2*ids[1:]+u]+=np.outer(t*length,w)
    supports=[]
    for wall,mid,k in piers:
        ids,a,loc=edges[wall];i=2*ids[np.argmin(abs(loc-step*round(mid/step)))]+a
        supports.append((wall,i,12*k))
    ix=np.array([s[1] for s in supports])
    ks=np.array([s[2] for s in supports])
    rows.append(ix);cols.append(ix);data.append(ks)
    K=coo_matrix((np.concatenate(data),(np.concatenate(rows),np.concatenate(cols))),shape=(2*N,2*N)).tocsc()
    area=np.bincount(cells.ravel())*(step/2)**2
    rel=nodes-np.average(nodes,axis=0,weights=area)
    couple=(rel[:,::-1]*[-1,1]*area[:,None]).ravel()/np.sum(area*(rel**2).sum(axis=1))
    totals=F.reshape(N,2,M).sum(axis=0)
    F+=np.outer(couple,[e*abs(totals[axis,j]) for j,(axis,e) in enumerate(twists)])
    D=splu(K).solve(F)
    assert np.max(abs(K@D-F))<1e-6
    reactions=D[ix]*ks[:,None]
    wallR={w:reactions[[key==w for key,i,k in supports]].sum(axis=0) for w in edges}
    drift=[]
    for a in (0,1):
        mask=ix%2==a
        assert np.allclose(reactions[mask].sum(axis=0),totals[a],atol=1e-5)
        drift.append(12*np.max(abs(D[a::2]-totals[a]/ks[mask].sum()),axis=0))
    S=abs(np.einsum('i,cij->cj',strain(0,0)[2],D[dofs]))*shear[:,None]*1000
    return dict(elements=len(pts),nodes=N,wall=wallR,piers=reactions,drift=np.array(drift),absolute=12*np.max(abs(D[1::2]),axis=0),
        zones={z:(int(sum(zone==z))*step**2,S[zone==z].max()) for z in zones},
        shear=S.max(),pier_motion=12*abs(D[ix]).max(),samples={key:S[i] for key,i in stations.items()},
        forces={name:abs(D[i]-D[j]).max(axis=0)*ka for name,(i,j,ka) in barsets.items()})
