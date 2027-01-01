# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Discrete simulation of rectangular concrete footings on layered soil."""
import math,itertools,sys,json,csv,re
from pathlib import Path
import numpy as np

def elastic(width,length,depth,contacts,moduli,lower=0):
    """Settlement in inches per kip, midpoint summation for 2:1 dispersion."""
    z=np.arange(.125,max(40.,4*width.max()),.25)
    inv=np.select([z+depth<contacts[0],z+depth<contacts[1]],[1/moduli[0],1/moduli[1]],default=1/moduli[2])
    total=np.cumsum((3*inv)/(width[:,None]+z)/(length[:,None]+z),axis=1)
    return total[np.arange(len(width)),np.maximum(160,np.rint(16*width).astype(int))-1]-(total[:,lower*4-1] if lower else 0)

def capacities(B,L,d,water,soil,fs,layers,contacts):
    gamma,angle,c=soil
    phi=math.radians(angle)
    def effective(z):
        return (layers[0][0]*z+sum((layers[i+1][0]-layers[i][0])*np.maximum(z-a,0) for i,a in enumerate(contacts))-62.4*np.maximum(z-water,0))/1000
    q=effective(d)
    g=(effective(d+B)-q)/B
    n=math.exp(math.pi*math.tan(phi))*math.tan(math.pi/4+phi/2)**2
    nc=(n-1)/math.tan(phi)
    ratio=B/L
    embed=np.minimum(d/B,1.)
    nq=n*q
    common=c*nc*(1+ratio*n/nc)*(1+.4*embed)
    depth=1+2*math.tan(phi)*(1-math.sin(phi))**2*embed
    base=(1-.4*ratio)*.5*g*B
    vesic=common+nq*(1+ratio*math.tan(phi))*depth+base*2*(n+1)*math.tan(phi)
    hansen=common+nq*(1+ratio*math.sin(phi))*depth+base*1.5*(n-1)*math.tan(phi)
    kp=math.tan(math.pi/4+phi/2)**2
    meyerhof=c*nc*(1+.2*kp*ratio)*(1+.2*math.sqrt(kp)*embed)+(nq+.5*g*B*(n-1)*math.tan(1.4*phi))*(1+.1*kp*ratio)*(1+.1*math.sqrt(kp)*embed)
    return (np.minimum(np.minimum(vesic,hansen),meyerhof)-q)/fs

def design_grid(load,d,contacts,soil,moduli,water,fs,fc,wcm,prices,concrete,improve,kg,params,margin,treatment=None):
    wall='wall' in load['element'].lower()
    width0=float(re.search(r'([0-9.]+) (?:ft|in)',load['element'])[1])
    b=np.arange(2.,max(44,width0+3),.25)
    l=np.maximum(width0,b) if wall else b
    col=load.get('web',12.) if wall else width0
    P=load['SERVICE_D_PLUS_L'][0];pu=load['STRENGTH_1.2D_1.6L'][0]
    i=int(d>=contacts[0])+int(d>=contacts[1])
    qa=capacities(b,l,d,water,soil[i],fs,soil,contacts)
    q=P/b/l
    vu=pu/(b*l)
    eff=np.full_like(b,8.)
    over=(b-col/12)/2
    phi=.75
    while True:
        one=vu*np.maximum(over-eff/12,0)*1000>phi*2*math.sqrt(fc)*12*eff
        punch=(pu-vu*((col+eff)/12)**2)*1000>phi*4*math.sqrt(fc)*4*(col+eff)*eff
        bad=one if wall else one|punch
        if not bad.any():break
        eff[bad]+=3
    t=eff+4
    mu=vu*np.maximum(over,0)**2/2*12000
    steel_req=np.maximum(mu/(.9*60000*.88*eff),np.maximum(12*t*.0018,12*eff*200/60000))
    best=np.full_like(b,np.inf);bar=np.zeros_like(b);spacing=np.zeros_like(b)
    for mark,area in [(5,.31),(6,.44),(7,.60),(8,.79),(9,1.),(10,1.27),(11,1.56)]:
        sp=np.minimum(np.floor(12*area/steel_req),12)
        qty=area*12/np.maximum(1,sp)
        use=(sp>=4)&(qty<best)
        best[use]=qty[use];bar[use]=mark;spacing[use]=sp[use]
    rho=best/(12*t)
    vol=b*l*t/12
    # The depth threshold triggers sloping of the entire cut. Integrate
    # the expanding rectangle from the base (working room on both sides).
    slope=params['slope']*d if d>params['cut'] else 0.
    exc=(b+2)*(l+2)*d+(b+l+4)*slope*d+4/3*slope**2*d
    cost=(vol*concrete+exc*prices['excavation']+(exc-vol)*prices['backfill'])/27+vol*2*rho*490*prices['steel']
    valid=(q<=qa/margin)&np.isfinite(cost)&(t<=d*12)
    if wall:
        p,H,_=load['0.6D_PLUS_W']
        n,_,M=load['SERVICE_D_PLUS_L_PLUS_W']
        weight=.15*vol+np.maximum(0,(d-t/12))*(b-col/12)*l*soil[0][0]/1000
        slide=(p+.6*weight)*math.tan(math.radians(soil[i][1]*2/3))/abs(H)
        eccentric=12*abs(M)/(n+weight)
        uplift=.6*(weight+load['DEAD_ONLY'][0])/abs(load['UPLIFT_W'][0])
        valid&=(slide>=1.5)&(uplift>=1.5)&(eccentric<=2*b)
    diameter=params['diameter']/12
    area=math.pi*diameter**2/4
    if improve and treatment is None:
        # Compare shorter treatments with the original penetration rule.
        answers=[]
        for length in sorted({params['minimum'],max(params['minimum'],min(params['maximum'],math.ceil(contacts[0]-d+2)))}):
            answers.extend(design_grid(load,d,contacts,soil,moduli,water,fs,fc,wcm,prices,concrete,improve,kg,params,margin,length))
        return answers
    if improve:
        stress=params['stress'];ns=params['ns']
        lower=elastic(b,l,d,contacts,moduli,treatment)*P
        need=np.maximum.reduce([np.full_like(b,params['area_floor']), (ns*q*1000/stress-1)/(ns-1),
            (ns*q*1000/np.maximum(.01,(1/margin-lower)*144*kg)-1)/(ns-1)])
        count=np.ceil(need*b*l/area)
        ar=count*area/(b*l)
        pitch=diameter+params['space']
        maxratio=area/(pitch**2*math.sqrt(3)/2)
        # Test the finite rectangle in both grid directions. Outer disks
        # must fit inside the footprint, not just their centre points.
        def packing(span,across):
            rows=np.floor((across-diameter)/(pitch*math.sqrt(3)/2))+1
            full=np.floor((span-diameter)/pitch)+1
            stagger=np.floor((span-diameter-pitch/2)/pitch)+1
            return np.ceil(rows/2)*full+np.floor(rows/2)*stagger
        valid&=count<=np.maximum(packing(b,l),packing(l,b))
        valid&=(ar<=maxratio)&(treatment<=params['maximum'])
        top=ns*q*1000/(1+(ns-1)*ar)
        settlement=top/144/kg+lower
        cost+=count*treatment*params['foot']+b*l/9*params['platform']
    else:
        count=ar=top=np.zeros_like(b);treatment=0
        settlement=elastic(b,l,d,contacts,moduli)*P
    valid&=settlement<=1/margin
    choices=[]
    for j in np.flatnonzero(valid):
        entry=dict(foundation_type='IMPROVED_SPREAD' if improve else 'SPREAD',B_in=round(12*b[j]),L_in=round(12*l[j]),
          thickness_in=int(t[j]),bearing_stratum=('I','II','III')[i],reinforcement_ratio=float(rho[j]),bar_size=int(bar[j]),bar_spacing_in=int(spacing[j]),
          q_net_ksf=float(q[j]),q_allow_net_ksf=float(qa[j]),settlement_in=float(settlement[j]),pier_count=int(count[j]),
          pier_diameter_in=params['diameter'] if improve else 0,pier_depth_ft=treatment,area_replacement_ratio=float(ar[j]),top_of_pier_stress_psf=float(top[j]),
          governing_constraint='BEARING' if q[j]/qa[j]>=settlement[j] else 'SETTLEMENT')
        if wall:entry.update(sliding_fs=slide[j],eccentricity_in=eccentric[j],uplift_fs=uplift[j])
        choices.append((float(cost[j]),entry))
    return choices

def combine(options,stations,margin):
    """Shortest path across footing widths. Edges enforce adjacent movement."""
    path=[]
    for i,choices in enumerate(options):
        if not choices:return
        costs=np.array([v for v,r in choices])
        s=np.array([r['settlement_in'] for v,r in choices])
        if i:
            limit=(stations[i]-stations[i-1])*12/500/margin
            links=np.where(abs(prev[:,None]-s)<=limit,total[:,None],np.inf)
            path.append(links.argmin(axis=0))
            costs+=links.min(axis=0)
        total=costs;prev=s
    idx=total.argmin()
    if not np.isfinite(total[idx]):return
    ans=[idx]
    for links in path[::-1]:ans.append(links[ans[-1]])
    return float(total[idx]),[a[k] for a,k in zip(options,reversed(ans))]
