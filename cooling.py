# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Screen modular heat rejection plants against hourly weather and equipment curves.
Preliminary simulation only. Engineering review required before reliance."""
import re,math,json,csv,sys,tempfile,zipfile
from pathlib import Path
from collections import Counter,defaultdict
import xml.etree.ElementTree as ET
import numpy as np
import openpyxl,ezdxf,pymupdf

def doclines(p):
    with zipfile.ZipFile(p) as z:
        return [''.join(x.text or '' for x in v.findall('.//{*}t')) for v in ET.fromstring(z.read('word/document.xml')).findall('.//{*}p')]

def weather(files):
    stations=defaultdict(list)
    pressures=defaultdict(list)
    for p in files:
        with p.open(encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                if row.get('REPORT_TYPE','').strip() not in ('FM-15','FM-16'):continue
                try:w,d=[float(row['Hourly'+t+'BulbTemperature'].strip().rstrip('s')) for t in ['Wet','Dry']]
                except (KeyError,ValueError):continue
                stations[row['STATION']].append((w,d))
                try:pressures[row['STATION']].append(float(row['HourlyStationPressure'].strip().rstrip('s'))*3386.389)
                except ValueError:pass
    a=max(stations.values(),key=len)
    counts=Counter((w//2*2+1,d//5*5+2.5) for w,d in a)
    wb,db,h=np.array([(w,max(w,d),8760*v/len(a)) for (w,d),v in sorted(counts.items())]).T
    w,d=np.array(a).T
    return wb,db,h,np.percentile(w,99),np.percentile(w,99.6),np.percentile(d,.4),np.mean(pressures[max(stations,key=lambda k:len(stations[k]))])

def idf(files):
    objs={}
    for p in files:
        for block in re.sub(r'!.*','',p.read_text(errors='ignore')).split(';'):
            fields=[s.strip() for s in block.split(',')]
            if len(fields)>2:objs[fields[1].lower()]=(fields[0].lower(),fields[2:])
    return objs

def performance(objs,machine,chilled):
    _,r=objs[machine.lower()]
    capacity,cop=map(float,r[:2])
    curves=[objs[x.lower()] for x in r[6:9]]
    def power(load,enter,n,on=None):
        x=(chilled-32)/1.8
        y=(enter-32)/1.8
        def bi(i):
            a,b,c,d,e,f,l,u,lo,hi=map(float,curves[i][1][:10])
            t=np.clip(y,lo,hi)
            v=np.clip(x,l,u)
            return a+v*(b+c*v)+t*(d+e*t)+f*v*t
        cap=capacity/1000*bi(0)
        kw=load*3.51685
        if on is None:on=np.clip(np.ceil(kw/cap),1,n)
        plr=kw/(cap*on)
        typ,z=curves[2]
        degree={'curve:quadratic':2,'curve:cubic':3}[typ]
        q=np.clip(plr,max(float(r[9]),float(z[degree+1])),float(z[degree+2]))
        mult=sum(float(z[j])*q**j for j in range(degree+1))
        return cap*on/cop*bi(1)*mult*np.minimum(1,plr/float(r[9])),on,cap*on/3.51685
    return power

def treatment_limits(files,criteria):
    # Read only the edition identified as adopted in the issued project memo.
    adopted,=[line for i,line in enumerate(criteria[:-1]) if 'Industrial Water Treatment' in line and 'Adopted' in criteria[i+1]]
    year=re.findall(r'\b\d{4}\b',adopted)[-1]
    prefix=adopted.split(',')[0].replace(' ','_')
    manual,=[p for p in files if p.name.startswith(prefix) and year in p.stem and p.suffix=='.pdf']
    agency,=[p for p in files if p.name.startswith('GSA_PBS-P100') and p.suffix=='.pdf' and p.stem.split('_')[-1] in ' '.join(criteria)]
    def text(p):
        with pymupdf.open(p) as doc:return ' '.join(' '.join(pg.get_text() for pg in doc).split())
    guide=text(agency)
    tab=guide.split('Table 5.2 Air Intake Minimum Separation Distances')[-1]
    separation=float(re.search(r'Cooling tower or evaporative condensers [\d.]+ ([\d.]+)',tab).group(1))
    doc=text(manual)
    limit=float(re.search(r'solubility limit is ([\d.]+) ppm \(as SiO2\)',doc).group(1))
    slope,intercept=map(float,re.search(r'pHeq = ([\d.]+) log TA \+ ([\d.]+)',doc).groups())
    raw=doc.split('Table A-2 Factor "B" for Temperature')[-1].split('Find value')[0]
    ts=[];bs=[]
    for m in re.finditer(r'\b(\d{2,3}0|[3-9]0)((?: (?:\d\.\d\d|--)){5})',raw):
        for i,b in enumerate(m[2].split()):
            if b!='--':
                ts.append(int(m[1])+2*i);bs.append(float(b))
    if len(ts)<30 or set(np.diff(ts))!={2} or any(v>0 for v in np.diff(bs)) or min(slope,intercept,separation,limit)<=0:
        raise ValueError('review temperature and intake tables')
    return ts,bs,slope,intercept,limit,separation

def air_distance(rectangles,intakes):
    return min(math.hypot(max(x-u,0,u-x-w),max(y-v,0,v-y-h))-r
               for x,y,w,h in rectangles for u,v,r in intakes)

def thermal_data(root):
    files=[p for p in root.glob('*/*') if p.is_file() and not p.is_symlink() and not p.parent.is_symlink() and p.parent.name!='output']
    docs={p.stem.split('_')[0]:doclines(p) for p in files if p.suffix=='.docx'}
    tables={}
    for p in files:
        if p.suffix=='.xlsx' and p.stat().st_size<600000:
            for sheet in openpyxl.load_workbook(p,data_only=True):
                tables[sheet.title]=list(sheet.values)
    def pdf(prefix):
        with pymupdf.open(next(p for p in files if p.name.startswith(prefix) and p.suffix=='.pdf')) as d:
            return ' '.join(' '.join(pg.get_text() for pg in d).split())
    brief=next(lines for lines in docs.values() if 'H_static (ft)' in lines)
    tables['_engineering']=treatment_limits(files,brief)
    inlets=[]
    groups=defaultdict(list)
    for row in tables['ChillerSchedule'][1:]:
        if row[0]:groups[row[1]].append(row)
    models={}
    catalog=pdf('VD-01').replace(',','')
    for row in tables['FanData'][1:]:
        name=row[0]
        if not isinstance(row[1],(float,int)):continue
        data=catalog.split(name+' ',1)[1].split()[:13]
        models[name]=tuple(map(float,data[:7]+data[8:13]))+tuple(row[5:7])
    limits=pdf('VD-03')
    mech=defaultdict(list)
    for p in files:
        if p.suffix=='.dxf' and 'SUPERSEDED' not in p.name.upper():
            for e in ezdxf.readfile(p).modelspace():
                if e.dxftype()=='CIRCLE' and e.dxf.layer=='M-EQPM-INTK':
                    inlets.append((e.dxf.center.x,e.dxf.center.y,e.dxf.radius))
                if e.dxftype()=='TEXT':mech[e.dxf.layer].append(e.dxf.text)
    if not inlets:raise ValueError('no roof intake symbols')
    tables['_inlets']=inlets
    zones=' '.join(mech['M-EQPM-ZONE'])
    framing=' '.join(mech['S-ROOF-ZONE'])
    boards=' '.join(' '.join(mech['E-POWR-ONEL']).split())
    obs=weather([p for p in files if p.suffix=='.csv' and 'LCD' in p.name])
    objects=idf([p for p in files if p.suffix=='.idf'])
    coeff=next(v for t,v in objects.values() if t=='coolingtowerperformance:yorkcalc')
    standards=pdf('UFC 3-410'.replace(' ','_'))
    adder=float(re.search(r'open cooling towers.*?add ([\d.]+) °F',standards,re.I)[1])
    weatherdata=(*obs[:3],obs[3]+adder,obs[4]+adder,obs[5],obs[6])
    plants={}
    for name,G in groups.items():
        r=G[0]
        machine=r[2]
        lim=list(map(float,limits.split(machine+' ')[1].split()[:7]))
        load=tables[name]
        design=next(row[1] for row in load if 'Design block' in str(row[0]))
        profile=np.array([row[:2] for row in load if isinstance(row[0],(float,int))]).T
        idx=brief.index(name,brief.index('H_static (ft)'))
        pump=list(map(float,brief[idx+1:idx+7]))
        board=next(b for b in tables if b.startswith('MCC-') and re.search(re.escape(b)+r' [^ ]+ [^ ]+ [^ ]+ BUS \S+ SERVES '+name+r'\b',boards))
        spare=next(row[1] for row in tables[board] if 'Spare capacity' in str(row[0]))
        for lines in docs.values():
            for text in lines:
                if board in text and 'reduce the spare' in text:
                    hp,eff,drive=map(float,re.search(r'([\d.]+) hp.*?efficiency of ([\d.]+) percent.*?efficiency of ([\d.]+)',text).groups())
                    spare-=len(set(re.findall(r'EF-[\w-]+',text)))*hp*.7457/(eff/100*drive)
        zone=list(map(float,re.search('ZONE '+name+r' .*?CLEAR AREA (\d+) FT X (\d+) FT.*?AT \((\d+),(\d+)\)',zones).groups()))
        psf=[tuple(map(float,row)) for row in re.findall('ZONE '+name+r'-\S+ ALLOWABLE SUPERIMPOSED LOAD (\d+) PSF ZONE LIMITS X (\d+) TO (\d+), Y (\d+) TO (\d+)',framing)]
        allocation=min(float(lines[i+j].replace(',','')) for lines in docs.values() for i,line in enumerate(lines)
                       if line.startswith(name+' - ') for j in ([2] if any('as amended' in t for t in lines) else [1]) if lines[i+j].replace(',','').isdigit())
        plants[name]=(len(G),lim,design,profile,pump,spare,zone,psf,allocation,performance(objects,machine,r[4]))
    return plants,models,tables,weatherdata,np.array(coeff,dtype=float),docs

def chemistry(root):
    sam=defaultdict(dict)
    fields=['Calcium','Silica','Total dissolved solids','Alkalinity','Sulfate']
    for p in root.glob('*/*.csv'):
        if p.is_symlink() or p.parent.is_symlink() or not p.name.startswith('WQP'):continue
        with p.open(encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                k=r['CharacteristicName']
                if k not in fields or r['ResultSampleFractionText']!='Dissolved' or not r['ResultMeasure/MeasureUnitCode'].lower().startswith('mg/l'):continue
                if k==fields[2] and 'ROE' not in r['ResultAnalyticalMethod/MethodName']:continue
                if r['ResultMeasureValue']:sam[r['ActivityStartDate']][k]=float(r['ResultMeasureValue'])
    date=max(day for day in sam if len(sam[day])==len(fields))
    ca,si,tds,*_=map(sam[date].get,fields)
    return date,ca,si,tds

def factors(root):
    path=next(p for p in root.glob('*/*.xlsx') if not p.parent.is_symlink() and not p.is_symlink() and 'NIST' in p.name)
    w=openpyxl.load_workbook(path,data_only=True,read_only=True)
    memo={r[0]:r[1] for r in w['DiscountRateMemo'].values if len(r)>1}
    rate=memo['DOE Real Discount Rate:']
    inflation=memo['Implied Long-term Inflation Rate']
    row=next(r for r in next(s for s in w if s.title.startswith('UPV - DOE')).values if r[3:6]==('Mountain','Commercial','Electricity') and r[1]=='ref')
    yrs=1+25
    escalation=float(re.search(r'increase by ([\d.]+) percent',next(x for p in root.glob('*/*.docx') if not p.is_symlink() and not p.parent.is_symlink() for x in doclines(p) if 'both rates will increase' in x))[1])/100
    return rate,yrs,row[5+yrs]-row[6],sum(((1+escalation)/(1+inflation)/(1+rate))**j for j in range(2,yrs+1)),sum((1+rate)**(-j) for j in range(2,yrs+1))

def screen(data,water,policy,data_cost):
    plants,models,tables,weatherdata,coeff,docs=data
    wb,db,h,summer,outage,winter,pressure=weatherdata
    motors={r[0]:r for r in tables['MotorData'][1:] if 'Premium' in str(r[3])}
    drives=dict(tables['Drives'][1:])['Drive efficiency at rated load']
    opt={r[1]:r[2] for r in tables['Options'][1:]}
    prices={r[0]:r[1] for r in tables['BudgetPricing'][1:]}
    rig,connect,controls=[r[1] for r in tables['Installation'][1:4]]
    service={r[0]:r[1:3] for r in tables['ServiceLife'][1:]}
    econ=next(v for v in docs.values() if '5. Basic design' in v)
    rates=' '.join(' '.join(v) for v in docs.values())
    def num(pattern):return float(re.search(pattern,rates,re.I)[1].rstrip('.'))
    energy=num(r'\$([\d.]+) per kWh')
    demand=num(r'\$([\d.]+) per kW per month')
    make=num(r'billed at \$([\d.]+) per 1,000 gallons of metered makeup')
    sewer=num(r'billed at \$([\d.]+) per 1,000 gallons of metered blowdown')
    treat=num(r'billed at \$([\d.]+) per 1,000 gallons of makeup water treated')
    alkalinity=num(r'alkalinity at ([\d.]+) ppm')
    minimum=num(r'Scaling Index of not less than ([\d.]+)')
    date,ca,si,tds=water
    ts,bs,slope,intercept,silica_limit,min_distance=tables['_engineering']
    money,years,ue,uw,un=data_cost
    def sat(t):
        p=611.21*np.exp((18.678-t/234.5)*t/(257.14+t))
        return .621945*p/(pressure-p)
    def enthalpy(t):return 1006*t+sat(t)*(2501000+1860*t)
    grid=np.linspace(-30,80,4401)
    grid_h=enthalpy(grid)
    wet=(wb-32)/1.8
    dry=(db-32)/1.8
    inlet=enthalpy(wet)
    humidity=np.maximum(.00001,((2501-2.326*wet)*sat(wet)-1.006*(dry-wet))/(2501+1.86*dry-4.186*wet))
    density=pressure/(287.05*(273.15+dry)*(1+1.608*humidity))
    def plant(key,plant,model,count,flow,floor,offset,basic=False):
        n,lim,design,profile,pump,spare,zone,psf,allocation,power=plant
        nominal,lo,hi,hp,bhp,air,width,depth,lbs,_,gap,noise,speed,free=models[model]
        motor=motors[hp]
        w=np.r_[wb,summer,outage]
        load=np.r_[np.interp(db,*profile),design,design]
        target=np.maximum(np.maximum(floor,w+offset),lim[4])
        target[-2:]=w[-2:]
        x=np.clip((w-32)/1.8,*coeff[:2])
        tensor=coeff[9:].reshape(3,3,3)
        poly=tensor[:,:,0,None]+tensor[:,:,1,None]*x+tensor[:,:,2,None]*x*x
        temp=target.copy()
        for _ in range(10):
            chill,on,cap=power(load,temp,n)
            on[-2:]=n
            chill,on,cap=power(load,temp,n,on)
            gpm=flow*on/n
            cells=np.clip(np.floor(gpm/max(lo,nominal*coeff[6])+1e-7),1,count)
            cells[-1]=count-1
            ratio=gpm/cells/nominal
            heat=load*12000+chill*3412.142
            span=heat/500/gpm
            t=np.clip(span/1.8,*coeff[2:4])
            c,b,a=poly[:,0]+t*poly[:,1]+t*t*poly[:,2]
            def approach(frac):
                fac=ratio/frac
                return 1.8*(c+fac*(b+a*fac))
            full=w+approach(1)
            temp=np.maximum(target,full)
        left,right=np.full(len(w),speed),np.ones(len(w))
        for _ in range(18):
            mid=(left+right)/2
            hot=w+approach(mid)>temp
            left=np.where(hot,mid,left)
            right=np.where(hot,right,mid)
        minimum_temp=w+approach(speed)
        natural=full+span*(1/free-1)
        duty=np.clip((natural-temp)/np.maximum(.01,natural-minimum_temp),0,1)
        fan=cells*bhp*.7457/(motor[4]/100)/drives*right**3*duty
        ref,static,pipe,condenser,pe,me=pump
        pumps=gpm*(static+(pipe+condenser)*(flow/n/ref)**2)/3960/pe*.7457/me
        total=chill+fan+pumps
        peak=total[:-2].max()
        def annual(v):return float(h@v[:-2])
        ret=temp[-2]+span[-2]
        if not ts[0]<=ret<=ts[-1]:raise ValueError('temperature outside adopted table')
        B=float(np.interp(ret,ts,bs))
        def psi(cycles):
            A=(math.log10(tds*cycles)-1)/10
            C=math.log10(ca*2.497*cycles)-.4
            D=math.log10(alkalinity)
            return 2*(9.3+A+B-C-D)-(slope*D+intercept)
        bounds=[1.01,silica_limit/si]
        if bounds[1]<bounds[0] or psi(bounds[0])<minimum:raise ValueError('infeasible chemistry')
        for _ in range(24):
            v=sum(bounds)/2
            bounds[int(psi(v)<minimum)]=v
        maxc=bounds[0]
        cycles=float(econ[base+5]) if basic else max(1.1,math.floor(maxc*100)/100)
        evap=gpm*span*.001
        drift=cells*(flow/count)*.002/100*right
        blow=np.maximum(0,evap/(cycles-1)-drift)
        makeup=evap+drift+blow
        wateruse=annual(makeup)*.06
        mat='SS-304'
        initial=count*(prices[model]*(1+opt[mat])+opt['DE-2']+opt[model]+rig*lbs+connect)+controls
        ae=annual(total)*energy+peak*demand*12
        # Saturated-exit economic basis, separately from the loss-factor ledger.
        ma=air*.000471947*cells[:-2]*np.maximum(free,right[:-2]*duty[:-2])*density
        exit_t=np.interp(inlet+heat[:-2]*.293071/ma,grid_h,grid)
        vapor=ma*(sat(exit_t)-humidity)*15.8503
        priced_blow=np.maximum(0,vapor/(cycles-1)-drift[:-2])
        priced_make=float(h@(vapor+priced_blow+drift[:-2]))*.06
        aw=priced_make*make+float(h@priced_blow)*.06*sewer
        om=priced_make*treat+count*service[mat][1]
        life=service[mat][0]
        rep=sum((initial-controls)/(1+money)**j for j in range(1+life,years,life))
        salvage=(initial-controls)*((1-years)%life)/life/(1+money)**years
        cost=initial+ae*ue+aw*uw+om*un+rep-salvage
        margins={'water allocation':1-wateruse/allocation,'electrical capacity':1-peak/spare,
          'condenser flow limit':min(flow/n/lim[2]-1,1-flow/n/lim[3],flow/count/lo-1,1-flow/count/hi),
          'tower capability':1-(temp[-2]-summer)/max(.01,math.ceil((temp[-2]-summer)*10)/10),
          'structural capacity':0}
        violation=max(0,temp.max()-lim[5])+max(0,peak/spare-1)+max(0,wateruse/allocation-1)+max(0,ratio.max()-coeff[7])+max(0,coeff[6]-ratio.min())+max(0,(load/cap-1).max())
        return dict(model=model,count=count,flow=flow,cycles=cycles,cost=cost,peak=peak,water=wateruse,viol=violation,
            margins=margins,motor=motor,off=np.array([w[:-2],db,h]+[z[:-2] for z in [load,on,cells,gpm,right,duty,span,temp,temp+span,chill,fan,pumps,total,makeup]]).T,
            point=[summer,design,heat[-2],flow,span[-2],temp[-2]-summer,temp[-2],ret,ratio[-2],cells[-2],outage,cap[-1],winter],
            balance=['loss-factor',annual(evap)*.06,annual(drift)*.06,annual(blow)*.06,wateruse,makeup[-2]*1440,cycles,maxc,psi(cycles)],
            energy=[annual(chill),annual(fan),annual(pumps),annual(total),peak,spare],
            lcc=[money,years,1,ue,uw,un,initial,ae,aw,om,ae*ue,aw*uw,om*un,rep,salvage,cost],floor=floor,offset=offset)
    for name,p in plants.items():
        n,lim,design,profile,pump,spare,zone,psf,allocation,power=p
        base=econ.index(name,econ.index('5. Basic design'))
        ref=plant(name,p,econ[base+2],int(econ[base+1]),float(econ[base+3].replace(',','')),float(re.search(r'floor (\d+)',econ[base+4])[1]),0,True)
        choices=[]
        for model,(nom,lo,hi,hp,_,_,a,b,lbs,_,gap,noise,*_) in models.items():
            if noise>102:continue
            for u,v in [(a,b),(b,a)]:
                cols=int((zone[0]-gap)//(u+gap))
                rows=int((zone[1]-gap)//(v+gap))
                for count in range(n,1+cols*rows,n):
                    layout=[(zone[2]+gap+j%cols*(u+gap),zone[3]+gap+j//cols*(v+gap),u,v) for j in range(count)]
                    separation=air_distance(layout,tables['_inlets'])
                    if separation<min_distance:continue
                    covered=[rating for x,y,w0,d0 in layout for rating,x0,x1,y0,y1 in psf if x<x1 and x+w0>x0 and y<y1 and y+d0>y0]
                    if len(covered)<count or lbs/a/b>min(covered):continue
                    high=min(lim[3]*n,(count-1)*min(hi,coeff[7]*nom))
                    low=max(lim[2]*n,count*max(lo,coeff[6]*nom))
                    if low>high:continue
                    for flow in np.unique(np.linspace(low,high,11)):
                        for offset in range(3,17):
                            q=plant(name,p,model,count,flow,lim[4],offset)
                            q['layout']=layout
                            q['intake']=separation
                            q['margins']['air intake']=1-min_distance/separation
                            q['margins']['structural capacity']=1-lbs/a/b/min(covered)
                            q['margins']['roof area']=1-((u+gap)*min(cols,count)+gap)*((v+gap)*math.ceil(count/cols)+gap)/(zone[0]*zone[1])
                            choices.append(q)
        def score(q):
            return (round(q['viol'],5),q['cost'] if policy=='COST' else q['peak'],q['cost'])
        q=min(choices,key=score)
        q['lcc']+=[ref['cost'],ref['cost']-q['cost']]
        yield name,q,len(choices)
