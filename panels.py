# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Condensed cantilevers for simulated precast wall studies. Dimensions in inches."""
import numpy as np
def cantilevers(widths,t,h,fc,joint,fraction=1.,cracked=.5):
    n=len(widths)
    K=np.zeros((1+2*n,1+2*n))
    E=57000*np.sqrt(fc)/1000
    for i,L in enumerate(widths):
        b=2*i+1
        EI=E*cracked*t*L**3/12*fraction
        GA=E/2.4*(5/6)*t*L*fraction
        at=np.ix_([0,b+1],[0,b+1])
        K[at]+=np.linalg.inv([[h**3/(3*EI)+h/GA,h*h/(2*EI)],[h*h/(2*EI),h/EI]])
        K[b,b]+=E*t*L/h
    slip=np.zeros((n-1,len(K)))
    for i in range(n-1):
        slip[i,1+2*i:5+2*i]=[1,widths[i]/2,-1,widths[i+1]/2]
    F=np.zeros(len(K));F[0]=1.
    u=np.linalg.solve(K+joint*slip.T@slip,F)
    shear=joint*slip@u
    axial=np.array(widths)*t*E/h*u[1::2]
    moments=[]
    for i,L in enumerate(widths):
        EI=E*cracked*t*L**3/12*fraction
        GA=E/2.4*(5/6)*t*L*fraction
        v,m=np.linalg.solve([[h**3/(3*EI)+h/GA,h*h/(2*EI)],[h*h/(2*EI),h/EI]],[u[0],u[2+2*i]])
        moments.append(abs(v*h)+abs(m))
    assert abs(sum(axial))<1e-7
    return 1/u[0],shear,np.array(moments),axial

def inertia(step,outline,holes,zones,G,ea,bars,areas,E,segments,dead,equipment,wallweight,coef,ecc,rigidity):
    pts,zone,nodes,cells,dofs,N,strain,shear,rows,cols,data=mesh(step,outline,holes,zones,G,ea)
    data[0]*=rigidity
    dims=outline.max(axis=0)
    mass=np.repeat((np.bincount(cells.ravel())*dead*step**2/4)[:,None],2,axis=1)
    for x,y,w in equipment:mass[np.argmin(np.sum((nodes-[x,y])**2,axis=1))]+=w
    springs=[]
    sections={}
    for name,(p,q) in bars.items():
        axis=int(p[0]==q[0])
        keep=(nodes[:,axis]>=min(p[axis],q[axis]))&(nodes[:,axis]<=max(p[axis],q[axis]))
        ids=np.flatnonzero(keep & (abs(nodes[:,1-axis]-p[1-axis])<=step*.501))
        ids=ids[np.argsort(nodes[ids,axis])]
        if len(ids)<2:continue
        a=ids[:-1];b=ids[1:]
        mask=(nodes[b,axis]-nodes[a,axis])==step
        i=2*a[mask]+axis;j=2*b[mask]+axis
        k=areas[name]*E/step
        if not len(i):continue
        rows.append(np.r_[i,j,i,j]);cols.append(np.r_[i,j,j,i]);data.append(np.repeat([k,k,-k,-k],len(i)))
        sections[name]=(i,j,k)
    for wall,segs in segments.items():
        axis=int(wall in 'WE')
        boundary=dims[1-axis] if wall in 'NE' else 0.
        if not segs:continue
        ids=np.flatnonzero(nodes[:,1-axis]==boundary)
        loc=nodes[ids,axis]
        width=np.minimum(loc+step/2,dims[axis])-np.maximum(loc-step/2,0)
        if callable(wallweight):
            tributary=wallweight(wall,np.maximum(loc-step/2,0),np.minimum(loc+step/2,dims[axis]))
            assert np.isclose(sum(tributary),wallweight(wall,0,dims[axis]))
            mass[ids,1-axis]+=tributary
        else:mass[ids,1-axis]+=wallweight*width
        for key,x,L,k in segs:
            overlap=np.maximum(0,np.minimum(loc+step/2,x+L)-np.maximum(loc-step/2,x))
            for i in np.flatnonzero(overlap):
                springs.append((wall,key,2*ids[i]+axis,12*k*overlap[i]/L))
    ix=np.array([s[2] for s in springs]);ks=np.array([s[3] for s in springs])
    rows.append(ix);cols.append(ix);data.append(ks)
    K=coo_matrix((np.concatenate(data),(np.concatenate(rows),np.concatenate(cols))),shape=(2*N,2*N)).tocsc()
    F=np.zeros((2*N,6))
    for a in range(2):
        m=mass[:,a]*coef
        rel=nodes-np.average(nodes,axis=0,weights=m)
        rot=(rel[:,::-1]*[-1,1]*m[:,None]).ravel()/np.sum(m*(rel**2).sum(axis=1))
        for j,d in enumerate([0,1,-1]):
            F[a::2,3*a+j]=m
            F[:,3*a+j]+=rot*(d*ecc[a]*dims[1-a]*m.sum())
    D=splu(K).solve(F)
    R=D[ix]*ks[:,None]
    for a in range(2):
        assert np.allclose(R[ix%2==a].sum(axis=0),F[a::2].sum(axis=0),atol=.005,rtol=.0001)
    wall={w:abs(R[[s[0]==w for s in springs]].sum(axis=0)) for w in segments}
    reactions={s[1]:abs(R[[r[1]==s[1] for r in springs]].sum(axis=0)) for s in springs}
    shearfield=abs(np.einsum('i,cij->cj',strain(0,0)[2],D[dofs]))*shear[:,None]*rigidity*1000
    totals={}
    for z in set(zone):
        means=[shearfield[(zone==z)&(pts[:,a]==v)].mean(axis=0) for a in range(2) for v in set(pts[zone==z,a])]
        totals[z]=np.max(means,axis=0)
    axial={name:np.max(abs(D[i]-D[j]),axis=0)*k for name,(i,j,k) in sections.items()}
    ax=[]
    for a in range(2):
        delta=[abs(D[2*nodes[:,1-a].argmin()+a,3*a+1:3*a+3]),abs(D[2*nodes[:,1-a].argmax()+a,3*a+1:3*a+3])]
        ax.append(float(np.clip(np.max((np.max(delta,axis=0)/(1.2*np.mean(delta,axis=0)))**2),1,3)))
        positions=nodes[:,1-a]
        for z in totals:
            active=zone==z
            for y in set(pts[active,1-a]):
                depth=np.count_nonzero(pts[:,1-a]==y)*step
                for j in range(3*a,3*a+3):
                    m=F[a::2,3*a];span=dims[1-a]
                    left=m@(span-positions)/span
                    force=left-m[positions<y].sum()
                    moment=left*y-m@np.maximum(y-positions,0.)
                    totals[z][j]=max(totals[z][j],1000*abs(force)/depth)
                    for name in axial:
                        if name.startswith('CH-') and bars[name][0][1-a]!=bars[name][1][1-a]:
                            axial[name][j]=max(axial[name][j],abs(moment)/depth)
                    for w in ('SN','WE')[a]:
                        wall[w][j]=max(wall[w][j],left if w in 'SW' else m.sum()-left)
    return wall,totals,axial,reactions,ax,12*np.max(abs(D),axis=0)
