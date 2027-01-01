# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Load local tender prices, drawings and schedules. No external services."""
import datetime as dt, re, math, json, openpyxl, pymupdf, ezdxf, itertools
from collections import defaultdict,Counter
from shapely.geometry import Point,LineString,Polygon,box
from shapely.ops import substring,unary_union

def locate(root,pattern):
    return next(f for f in sorted(root.rglob(pattern)) if not any(k in str(f).lower() for k in ('superseded','obsolete','archive/')))

def readpdf(root,pattern):
    with pymupdf.open(locate(root,pattern)) as doc:return '\n'.join(line.strip() for pg in doc for line in pg.get_text().splitlines())

def book(root,pattern):
    return openpyxl.load_workbook(locate(root,pattern),data_only=True,read_only=True)

def dollars(text):
    return [float(v.replace(',','')) for v in re.findall(r'\$([\d,]+\.\d\d)',text)]

def inputs(root,wb,rfp):
    cost=locate(root,'Labor_Unit*.xlsx').parent
    labor=book(cost,'Labor_Unit*.xlsx')
    payroll=book(cost,'Payroll*.xlsx')
    rates={str(a):v for a,_,_,v in next(w for w in payroll if 'Burden' in w.title).values if isinstance(v,(int,float))}
    wage=locate(cost,'*.txt')
    schedule=wage.read_text(errors='replace')
    loaded={}
    for k,g,desc,code in list(payroll['Class_Assignment'].values)[3:]:
        if not g:continue
        section=schedule.split(g)[1]
        i={'LINEMAN':0,'EQSPEC':1,'GROUNDMAN':2,'LAB1':0,'LAB3':2,'LAB4':3}.get(k,0)
        base,fringe=map(float,re.findall(r'\$\s*(\d+\.\d+)\s+(\d+\.\d+)',section)[i])
        if 'SPLICER_IN'==k:base*=1.05
        tax=sum(rates[x] for x in ('FICA','FUTA','CA_SUI',str(code)))
        j=len(loaded)+2
        wb['LaborRates'].append([k,g,desc,base,fringe,tax,f'=D{j}*(1+F{j}/100)+E{j}'])
        loaded[k]=base*(1+tax/100)+fringe
    rental=readpdf(cost,'Rental*.pdf')
    owned=readpdf(root,'EP*Vol7*.pdf')
    fuel=dollars(readpdf(cost,'Fuel*.pdf'))
    diesel=min(x for x in fuel if x<20)
    equipment={}
    crews=defaultdict(lambda:[0,0])
    for c,n,t,k,desc,_,qty in list(labor['Crews'].values)[4:]:
        if not k:continue
        if k in loaded:crews[c][0]+=loaded[k]*qty/n
        else:
            if k not in equipment:
                if k.startswith('RQ-'):
                    hourly=dollars(rental.split(k)[1])[0]
                    source='Rental quote'
                else:
                    line=owned.rsplit('\n'+k+'\n',1)[1].splitlines()
                    fuelcost,fog,total=map(float,[line[2],line[3],line[7]])
                    kind=re.search(r'\n(D-off|D-on|G)\n',owned.split('\n'+k+'\n')[1][:340].replace('\r',''))
                    ratio=diesel/2.26 if kind and kind[1]=='D-off' else max(x for x in fuel if x<20)/2.49
                    hourly=total+(fuelcost+fog)*(ratio-1)
                    source='EP 1110-1-8 Region VII, fuel adjustment estimate'
                equipment[k]=hourly
                wb['EquipmentRates'].append([k,desc,source,hourly])
            crews[c][1]+=equipment[k]*qty/n
    units={}
    pull_note=next(r[0] for r in labor['Notes'].values if 'mechanical cable puller' in str(r[0]))
    pull_factor=float(re.search(r'use ([0-9.]+) multiplier',pull_note)[1])
    pull_codes=set(re.findall(r'[A-Z]{2,}-[A-Z]+',pull_note.split(';')[0]))
    for k,desc,u,mh,base,c,*_ in list(labor['LaborUnits'].values)[5:]:
        if not k:continue
        if 'P-405' in base:mh*=67/80
        if k in pull_codes:mh*=pull_factor
        if k in ('XARM','GUY','STRING'):mh*=.85
        units[k]=(u,mh,*crews[c],0)
    quote=readpdf(cost,'Supplier*.pdf')
    idx=json.loads(locate(cost,'BLS*.json').read_text())['Results']['series']
    series=next(s for s in idx if s['seriesID'] in quote and 'series\n'+s['seriesID']+' ' in quote or s['seriesID'] in quote and s['seriesID']+' (' in quote)
    factor=float(series['data'][0]['value'])/float(re.search(r'base month [^(]+\(([\d.]+)\)',quote)[1])
    for code,desc,u,price,waste in re.findall(r'\n\d+\n([A-Z][\w./-]+)\n(.{1,180}?)\n([A-Z]+)\n\$([\d,.]+)\n([\d.]+)\s*%',quote,re.S):
        units[code]=(u,0,0,0,float(price.replace(',',''))*(1+float(waste)/100)*1.095*(factor if '(I)' in desc else 1))
    table=book(root,'UFS*.xlsx')['Table 4-2']
    points=sorted((r[5].date(),r[6]) for r in table.values if isinstance(r[5],dt.datetime) and isinstance(r[6],float))
    def index(date):
        d=dt.date.fromisoformat(date)
        for (a,x),(b,y) in zip(points,points[1:]):
            if a<=d<=b:return x+(y-x)*(d-a)/(b-a)
        raise ValueError('outside escalation coverage')
    dates=re.findall(r'\d{4}-\d\d-\d\d',rfp.split('1.1 Schedule')[1].split('1.2 ')[0])
    months=int(re.search(r'duration (\d+)',rfp)[1])
    size=float(re.search(r'programmed\s+amount of \$([\d,]+)',rfp)[1].replace(',',''))
    sub=float(re.search(r'(\d+) percent subcontracting',rfp)[1])
    profit=20*.08+15*.09+5*.06+5*.07+15*(.12-.07*(size-1e5)/4.9e6)+15*(.03+.09*(months-1)/23)+25*(.12-.09*sub/80)
    params={'jooh_pct':9.5,'hooh_pct':4.5,'profit_pct':profit,'bond_rate_pct':0,'escalation_factor':index(dates[-1])/index(dates[0]),'contingency_pct':5,'sioh_pct':5.7,'area_cost_factor_applied':1,'wage_determination':wage.stem.replace('_',' ')}
    return units,params,dollars(readpdf(cost,'Surety*.pdf'))[:5],dollars(readpdf(cost,'Subcontract*HDD*.pdf')),dollars(readpdf(cost,'Subcontract*Bore*.pdf')),quote,months
