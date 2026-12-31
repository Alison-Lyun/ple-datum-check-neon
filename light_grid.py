# Copyright 2027 Datum Check contributors. Apache-2.0.
"""LM-63 quadrant tables on a one foot grid with a diffuse return component."""
def intensity(p):
    f=np.fromstring(p.read_text(errors='ignore').split('TILT=NONE')[1],sep=' ')
    nv,nh=map(int,f[3:5])
    v=f[13:13+nv];h=f[13+nv:13+nv+nh]
    table=f[13+nv+nh:].reshape(nh,nv)*f[2]
    avg=np.trapezoid(table,h,axis=0)/(h[-1]-h[0]) if nh>1 else table[0]
    lumens=-np.pi*np.dot(np.diff(np.cos(np.radians(v))),avg[:-1]+avg[1:])
    def calc(x,y,z):
        r2=x*x+y*y+z*z
        theta=np.degrees(np.arccos(z/np.sqrt(r2)))
        phi=np.degrees(np.arctan2(abs(y),abs(x)))
        if nh==1:I=np.interp(theta,v,table[0])
        else:
            i=np.clip(np.searchsorted(v,theta),1,nv-1);j=np.clip(np.searchsorted(h,phi),1,nh-1)
            a=(theta-v[i-1])/(v[i]-v[i-1]);b=(phi-h[j-1])/(h[j]-h[j-1])
            def at(k):return table[k,i-1]*(1-a)+table[k,i]*a
            I=at(j-1)*(1-b)+at(j)*b
        return I*z/r2**1.5
    return lumens,calc
def illumination(base,out,rooms,lamps):
    surfaces={str(r[0]):tuple(map(float,r[6:9])) for r in table(base,'A-*_Room*.xlsx')}
    powers={r[0]:float(r[4]) for r in table(base,'E-*_Luminaire*.xlsx')}
    optics={p.stem:intensity(p) for p in base.rglob('*.ies') if p.stem in powers}
    llf,=floats(r'light loss factor of ([\d.]+)',extract(base,'PCB*pdf'))
    targets=re.findall(r'([A-Za-z ,()/]+)\n(\d+)\n(\d+)\n?',out.std.split('11.6 Interior')[-1])
    power=total=0
    for key,(origin,(w,d,ht),name) in rooms.items():
        c,r,f=surfaces[key]
        wall=2*ht*(w+d);area=w*d;surface=2*area+wall
        rho=((c+f)*area+r*wall)/surface
        group=lamps[key]
        typ=group[0][0]
        original=np.array([pt-origin for _,pt in group])
        lm,calc=optics[typ]
        z=original[0,2]-2.5
        assert z>0
        x,y=np.meshgrid(np.arange(max(1,int(w)))+.5,np.arange(max(1,int(d)))+.5)
        word=next((a for a in ('office','conference','training','lobby','break','electrical','mechanical','corridor','toilet','janitor','storage') if a in name.lower()),'communications')
        target,ratio=next(((int(a),int(b)) for t,a,b in targets if word in t.lower()),(30,3))
        def evaluate(n):
            nx=max(1,min(n,math.floor(math.sqrt(n*w/d)+.5)));ny=math.ceil(n/nx)
            coords=original[:,:2] if n==len(group) else [((j%nx+.5)*w/nx,(j//nx+.5)*d/ny) for j in range(n)]
            grid=sum(calc(x-u,y-v,z) for u,v in coords)*llf
            avg=grid.mean()
            bounce=rho/(1-rho)*max(0,lm*n*llf-avg*area)/surface
            return avg+bounce,grid.min()+bounce,(avg+bounce)/(grid.min()+bounce)
        def passes(a):return a[0]>=target*.9 and a[2]<=ratio*1.1
        previous=evaluate(len(group))
        for n in range(max(1,int(.6*target*area/(llf*lm))),max(4*len(group),60)):
            result=previous if n==len(group) else evaluate(n)
            if passes(result):break
        else:raise ValueError('lighting infeasible '+key)
        if not passes(previous):
            out.find(single(base,'*.ifc').name,'Room '+key,f'Insufficient illuminance or poor uniformity for {len(group)} {typ} luminaires: {previous[0]:.2f} fc, ratio {previous[2]:.3f}',f'Increase quantity to {n} luminaires of type {typ} per PCB-01 8, {result[0]:.2f} fc.')
        watts=powers[typ]*n
        total+=area;power+=watts
        out.data['Photometric'].append([key,typ,n,*map(float,result),watts/area,target,ratio,float(area)])
    out.lpd=power/total
