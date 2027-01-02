# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Read live soil, owner, load and cost tables for a simulated footing trade study."""
import ezdxf,pymupdf,openpyxl,xlrd
from zipfile import ZipFile
from xml.etree.ElementTree import fromstring
from collections import defaultdict
import tempfile
def foundations(root,dest,policy,brief_path):
    def one(pattern):
        p,=[p for p in (root/'project').rglob(pattern) if not re.search(r'cancelled|superseded|archive',str(p),re.I)]
        return p
    def doc(pattern):
        return [''.join(p.itertext()) for p in fromstring(ZipFile(one(pattern)).read('word/document.xml')).findall('.//{*}p')]
    def pdf(pattern):
        with pymupdf.open(one(pattern)) as f:return ' '.join(' '.join(p.get_text().split()) for p in f)
    def num(s,pattern):return float(re.search(pattern+r'\s*([0-9]+(?:\.[0-9]+)?)',s,re.I)[1])
    def rows(pattern):return list(openpyxl.load_workbook(one(pattern),data_only=True).active.values)
    owner=doc('*Basis_of_Design*.docx');criteria=' '.join(owner)
    civil=pdf('*groundwater*.pdf')
    geo=pdf('*Data_Report*.pdf')
    kgs=pdf('*budget_proposal*.pdf').replace(',','')
    ahj=pdf('*AHJ*.pdf')
    rfi={r[0]:r[4] for r in rows('*RFI*log*.xlsx')[1:] if r[5]=='CLOSED'}
    memo=' '.join(doc('*load_combination*.docx'))
    assert 'LAYERED ELASTIC COMPRESSION' in str(rfi) and 'middle third' in memo and 'nearest 3 in' in criteria
    station=re.search(r'station (USC\d+)',ahj)[1]
    period=re.search(r'(\d{4}-\d{4}) normals period',ahj)[1]
    old=re.search(r'(\d{4}-\d{4}) return-period tables',ahj)[1]
    with one('*'+period+'*afzndx*.txt').open() as f:afi=int(re.match(r'\d+',next(x for x in f if x.startswith(station)).split()[-1])[0])
    legacy=xlrd.open_workbook(str(one('*'+old+'*.xls')))
    previous=next(r[-1].value for sh in legacy.sheets() for r in sh.get_rows() if int(station[-6:]) in [v.value for v in r])
    choices=re.findall(r'bearing surface (\d+) in',ahj)
    frost=int(choices[int(afi>num(ahj,'not exceeding'))])
    hazard=dict(afi_100yr_F_days=afi,afi_product_period=period,frost_depth_in=frost,superseded_product_period=old,superseded_afi_100yr_F_days=previous)
    proposal=one('*budget_proposal*.pdf').name
    references=pdf('*GEC13*.pdf')
    ufc=pdf('UFC_3-220-01_*.pdf')
    spec=pdf('UFGS_03_30*.pdf')
    params=dict(diameter=int(num(kgs,r'by our rig\)')),space=num(kgs,'between adjacent piers'),minimum=int(num(kgs,'Minimum treatment depth below footing soffit')),maximum=int(num(kgs,'Maximum treatment depth below footing soffit')),stress=num(kgs,'Maximum design top-of-pier stress'),ns=num(references,r'rigid footings a somewhat higher stress ratio \('),slope=num(civil,r'Maximum open-cut side slope [ .]+'),cut=num(civil,r'Open-cut side slope required below [ .]+'),foot=num(kgs,r'per vertical foot \$'),platform=num(kgs,r'geosynthetic \$'))
    params['area_floor']=num(references,'minimum replacement ratio of')
    if not 0<params['area_floor']<1:raise ValueError('check replacement ratio units')
    test=num(kgs,r'modulus test each \$')
    rig=num(kgs,r'per rig \$');capacity=int(num(kgs,'AT MOST'))
    days=num(civil,'duration allowance [ .]+')
    stop=num(criteria,r'shall not exceed (?=\d+ ft)')
    bid=rows('*bid_schedule*.xlsx')[1:]
    concrete={int(num(t,"fc =|f'c =")):v for _,t,u,v in bid if "f'c =" in t}
    prices={key:next(r[-1] for r in bid if key in r[1].lower()) for key in ['steel','excavation','backfill','dewatering']}
    structure=defaultdict(dict)
    with one('*base_reactions.csv').open() as f:
        reader=csv.reader(f)
        head=next(r for r in reader if r and r[0]=='pad')
        for pad,tag,element,case,*other in reader:
            r=structure[pad].setdefault(tag,dict(element=element))
            r[case]=list(map(float,other[:3]))
    m=ezdxf.readfile(one('*column_grid*.dxf')).modelspace()
    grid={x.dxf.text.split()[0]:x.dxf.text for x in m.query('TEXT') if ' STA ' in x.dxf.text}
    lab=rows('*laboratory*.xlsx')
    strings=re.search(r'\(deg\) \(ksf\) ((?:P\d+ )+)I (.*?) Effective-stress',geo)
    pads=strings[1].split();rows_data=('I '+strings[2]).split()
    soil=[];moduli=[]
    for i in range(3):
        j=i*(4+len(pads));soil.append(tuple(map(float,rows_data[j+1:j+4])))
        moduli.append(list(map(float,rows_data[j+4:j+4+len(pads)])))
    site={};strategies={};descriptions={}
    margin=1.02 if policy=='COST' else 1.07
    for pad,bytag in structure.items():
        idx=pads.index(pad.split('-')[-1])
        es=[v[idx] for v in moduli]
        occ,*ex=owner[owner.index(pad)+2:owner.index(pad)+6]
        fs=num(ufc,re.escape(occ))
        sulfate=max(r[9] for r in lab if r[0]==pad and isinstance(r[9],(int,float)))
        sc='S2' if sulfate>.2 else 'S1' if sulfate>=.1 else 'S0'
        ex.append(sc)
        limits=[re.search(r'\b'+v+r' (N/A|0\.\d+) \d+ (\d{4})\b',spec) for v in ex]
        wcm=min(float(m[1]) for m in limits if m[1]!='N/A')
        fc=min(f for f in concrete if f>=max(int(m[2]) for m in limits))
        water=num(civil,pad+r' PZ-\d+')
        kg=num(kgs,pad+r' (?=\d+ MT-)')
        borings=sorted(tuple(map(float,v)) for v in re.findall(pad+r' B-[\w-]+ ([\d.]+) ([\d.]+) ([\d.]+)',geo))
        assert len(borings)>=2
        for tag,r in bytag.items():
            note=grid[pad+'-'+tag];r['sta']=num(note,'STA')
            if 'WALL' in note:r['web']=num(note,'WALL t=')
        tags=sorted(bytag,key=lambda t:bytag[t]['sta'])
        stations=[bytag[t]['sta'] for t in tags]
        contacts=[]
        for x in stations:
            a=round(float(np.interp(x,*list(zip(*borings))[:2])),1)
            contacts.append((a,a+borings[0][2]))
        site[pad]=dict(occupancy_class=occ,fs_bearing=fs,sulfate_pct=sulfate,sulfate_exposure_class=sc,exposure_classes=ex,fc_psi=fc,max_wcm=wcm)
        descriptions[pad]=(water,kg,es,contacts,stations)
        options=[]
        for improve in [False,True]:
            opt=None
            for depth in range(frost,int(stop)*12+1,3):
                d=depth/12
                dep=math.ceil(max(0,d-water)*days)
                fixed=prices['dewatering']*dep+test*improve
                if opt and fixed>=opt[0]:continue
                trial=[design_grid(bytag[t],d,z,soil,es,water,fs,fc,wcm,prices,concrete[fc],improve,kg,params,margin) for t,z in zip(tags,contacts)]
                plan=combine(trial,stations,margin)
                if not plan:continue
                cost,entries=plan
                if opt and cost+fixed>=opt[0]:continue
                f={k:v for k,(price,v) in zip(tags,entries)}
                bound=max((v['settlement_in'],'SETTLEMENT') for v in f.values())
                bound=max(bound,max((v['q_net_ksf']/v['q_allow_net_ksf'],'BEARING') for v in f.values()))
                for j in range(1,len(tags)):
                    ratio=abs(entries[j-1][1]['settlement_in']-entries[j][1]['settlement_in'])*500/(12*(stations[j]-stations[j-1]))
                    bound=max(bound,(ratio,'ANGULAR_DISTORTION'))
                opt=(cost+fixed,dict(**site[pad],bearing_depth_in=depth,improved=improve,dewatering_days=dep,governing_constraint=bound[1],foundations=f),dict(zip(tags,[v for v,r in entries])))
            if opt is None:raise ValueError('No feasible design for '+pad+' / '+str(improve))
            options.append(opt)
        strategies[pad]=options
    def price(keys):return sum(strategies[p][i][0] for p,i in zip(structure,keys))+rig*math.ceil(sum(keys)/capacity)
    strategy=min(itertools.product([0,1],repeat=len(structure)),key=price)
    total=price(strategy)
    final={p:strategies[p][i][1] for p,i in zip(structure,strategy)}
    improved=[p for p,r in final.items() if r['improved']]
    mobilised=math.ceil(len(improved)/capacity)
    info=dict(campus_total_cost_usd=total,frost_depth_in=frost,afi_100yr_F_days=afi)
    plan=dict(stress_concentration_ratio_ns=params['ns'],pier_diameter_in=params['diameter'],
        rigs_mobilised=mobilised,mobilisation_cost_usd=mobilised*rig,pads_improved=improved,
        rig_assignments={f'RIG-{i+1}':improved[i*capacity:(i+1)*capacity] for i in range(mobilised)},
        modulus_tests={p:1 for p in improved},pads={})
    for p in improved:
        work=final[p]['foundations'].values()
        plan['pads'][p]=dict(stiffness_modulus_pci=descriptions[p][1],treatment_depth_ft=max(r['pier_depth_ft'] for r in work),
             total_pier_lf=sum(r['pier_count']*r['pier_depth_ft'] for r in work))
    comparison={p:dict(governing_constraint=final[p]['governing_constraint'],foundation_decision=next(iter(final[p]['foundations'].values()))['foundation_type'],
        spread_only_cost_usd=opts[0][0],improved_cost_usd=opts[1][0]) for p,opts in strategies.items()}
    report=dict(frost=hazard,pads=comparison,campus=dict(rigs_mobilised=mobilised,mobilisation_cost_usd=mobilised*rig,
        total_cost_usd=total,pads_improved=improved),rejected_criteria=['presumptive bearing','adjacent parcel','superseded climate table','hydraulic structure load factors'])
    schedule=openpyxl.load_workbook(one('*foundation_schedule*EMPLATE.xlsx'))
    register=openpyxl.load_workbook(one('*register_template.xlsx'))
    tab=schedule['FOUNDATION SCHEDULE'];reg=register['CONSTRAINT REGISTER']
    for sheet in [tab,reg]:sheet.delete_rows(2,sheet.max_row-1)
    def cite(doc,clause,req,val,unit='',scope='all pads',note='Applied',kind='HARD'):
        reg.append([f'R{reg.max_row:03d}',doc,clause,req,str(val),unit,kind,scope,note])
    geo_doc=one('*Data_Report*.pdf').stem
    local=one('*AHJ*.pdf').stem
    basis=one('*Basis_of_Design*.docx').stem
    ground='UFC 3-220-01 Change 3'
    for clause,name,value,unit in [
        ('2-4.7.1','Net bearing analysis','three methods',''),('2-4.7.1','Total movement',1,'in'),('2-4.7.1','Angular distortion','1/500','ratio'),
        ('2-4.7.1','Column pad width',24,'in'),('2-4.7.1','Continuous footing width','max(18, wall + 8)','in'),
        ('2-4.8.1','Minimum depth',18,'in'),('2-4.8.1','Cost comparison','spread / improved','USD'),('2-4.8.4','Local frost depth',frost,'in'),
        ('2-4.5.2','Presumptive values','no exception','')]:cite(ground,clause,name,value,unit)
    cite(local,'Amendment 3','Station '+station+' '+period,afi,'F-days')
    cite(local,'Amendment 3','Minimum frost embedment',frost,'in')
    cite(local,'Amendment 4','Site-specific analysis','required')
    cite(one('*afzndx*.txt').stem,station,'100-year return period',afi,'F-days')
    for section,rule,value in [('2','Drained unit weight, friction and cohesion',soil),('4','Station interpolation','linear to 0.1 ft'),('7','Reject preliminary pressure','site analysis')]:
        cite(geo_doc,section,rule,value)
    for clause,req,val in [('Eq. 5-15','General bearing','drained'),('Table 5-2','Bearing factors','friction angle'),('Figure 5-6','Water correction','effective weight'),('5-3.3','Geometry corrections','shape and depth')]:
        cite('UFC 3-220-20',clause,req,val)
    for clause,req,val in [('4.2.1','Rigid footing stress concentration',params['ns']),('Eq. 5-11','Total movement','upper plus lower'),('Eq. 5-12','Top stress','ns*q/(1+(ns-1)*Ra)'),('Eq. 5-13','Upper zone','qg/kg'),('Eq. 5-14','Lower zone','sum of stress times H over Es')]:
        cite('FHWA GEC 13 Vol 1 Chapter 5',clause,req,val)
    for key,rule,unit in [('diameter','Installed aggregate pier diameter','in'),('minimum','Minimum treatment depth','ft'),('maximum','Maximum treatment depth','ft'),('stress','Maximum top-of-pier stress','psf')]:
        cite(proposal,'2',rule,params[key],unit,'improved')
    cite(proposal,'4','Mobilisation per rig',rig,'USD')
    cite(proposal,'4','Pads per rig',capacity,'pads')
    cite(proposal,'5','Production modulus verification test',1,'test per improved pad','improved',f'Allow USD {test} per improved pad.')
    cite('EM 1110-2-2104','5.1','Concrete shear strength without shear reinforcement','Vc only','strength','footings','Use the ACI reference for the shear model. Project load memo governs in place of hydraulic load factors.')
    cite(one('*BIM*standard*.md').name,'Rev. 2','Foundation geometry and ground improvement plan','all foundations, zero pier fields for shallow units','JSON','campus','Preserve common pad bearing level and whole pier quantities.',kind='SOFT')
    cite(one('*schedule_TEMPLATE*.xlsx').name,'FOUNDATION SCHEDULE','One row per foundation','all pads','schedule','campus','Retain the template fields and units.',kind='SOFT')
    for key,val in [('Side slope',params['slope']),('Slope threshold ft',params['cut']),('Dewatering days per foot',days),('Working room ft',1)]:
        cite(one('*groundwater*.pdf').stem,'3',key,val)
    cite('EM 1110-2-2000','Table 2-2','Moderate water-soluble sulfate threshold',0.10,'percent',note='Assign S1 from 0.10 through 0.20 percent.')
    cite('EM 1110-2-2000','Table 2-2','Severe water-soluble sulfate above',0.20,'percent',note='Assign S2 above this concentration.')
    for exposure,section in [('F','2.5.2.2'),('S','2.5.2.4'),('W','2.5.2.6'),('C','2.5.2.3')]:
        for cls in sorted({x for v in final.values() for x in v['exposure_classes'] if x.startswith(exposure)}):
            match=re.search(r'\b'+cls+r' (N/A|0\.\d+) \d+ (\d{4})\b',spec)
            affected=', '.join(k for k,v in final.items() if cls in v['exposure_classes'])
            cite('UFGS 03 30 00',section,'Durability '+cls+' minimum compressive strength',int(match[2]),'psi',affected,'Take the largest required strength and round up to a priced mix.')
            if match[1]!='N/A':cite('UFGS 03 30 00',section,'Durability '+cls+' maximum w/cm',float(match[1]),'ratio',affected,'Use the most restrictive applicable limit.')
    for section,name,v in [('2','Occupancy and exposure','per pad'),('3','Restrictive exposure governs','min w/cm, max strength'),('3','Steel yield psi',60000),('3','Reinforcement ratio floor',.0018),('3','Effective depth in','t-4'),('3','Concrete and steel pcf','150, 490'),('4','Grid in',3),('4','Minimum thickness in',12),('4','Shared depth limit ft',stop)]:
        cite(basis,section,name,v)
    for k,v in rfi.items():
        if re.search(r'(?i)settlement|layered|isolated|bearing capacity|foundation support|preliminary',v):
            cite(one('*RFI*log*.xlsx').stem,k,'Closed clarification',v[:160])
    for c,row in [('2','Service bearing and movement: D + L'),('2','One-way and two-way footing shear and flexure: 1.2D + 1.6L'),('2','Sliding: 0.6D + W'),('2','Eccentricity: D + L + W'),('2','Uplift: wind'),('3','Middle third: B/6'),('3','Base friction: 2/3 phi, no passive credit'),('3','Uplift: 0.6 times permanent resistance')]:
        cite(one('*load_combination*.docx').stem,c,'Load and stability',row)
    cite('UFC 3-301-01','2-4.3','Load combinations','structural load memo')
    cite(one('*bid_schedule*.xlsx').stem,'unit_prices','Concrete, steel, excavation, backfill, dewatering',str((concrete,prices)),'USD')
    cite(one('*laboratory*.xlsx').stem,'notes','Governing sulfate','larger of two tests')
    cite(one('*groundwater*.pdf').stem,'2','Stabilised piezometers',{p:t[0] for p,t in descriptions.items()},'ft')
    cite(proposal,'3','Tested modulus',{p:t[1] for p,t in descriptions.items()},'pci')
    cite(geo_doc,'2','Elastic moduli',{p:t[2] for p,t in descriptions.items()},'ksf')
    for occ in sorted({v['occupancy_class'] for v in final.values()}):
        affected=[p for p,v in final.items() if v['occupancy_class']==occ]
        cite(ground,'Table 2-3',occ,final[affected[0]]['fs_bearing'],'ratio',', '.join(affected))
    cite(ground,'2-4.6.4','Presumptive bearing pressures','preliminary only',note='Reject for design. Calculate net bearing from the site strata.')
    cite(ground,'2-4.7.7','Reinforcement in footings over 3 feet',.0015,'ratio',note='Owner minimum 0.0018 is higher. Check allocation to faces before release.')
    cite(ground,'2-4.7.7','Maximum reinforcement spacing',12,'in')
    cite(ground,'2-4.7.7','Minimum reinforcement bar number',4,'US bar')
    cite('FHWA GEC 13 Vol 1 Chapter 5','4.2.1','Minimum area replacement ratio',params['area_floor'],'fraction','improved','Adopt recommended minimum and round pier count upward.')
    cite('FHWA GEC 13 Vol 1 Chapter 5','4.2.3.1','Upper zone compression','pier stress / stiffness','in','improved')
    cite('FHWA GEC 13 Vol 1 Chapter 5','4.2.3.2','Lower zone compression','layered elastic','in','improved')
    cite(proposal,'2','Clear spacing between adjacent piers',params['space'],'ft','improved','Stagger rows within each footing')
    cite(one('*RFI*log*.xlsx').stem,'RFI-019','Midpoint layer thickness',.25,'ft')
    cite(one('*RFI*log*.xlsx').stem,'RFI-019','Minimum compression integral depth',40,'ft',note='Use at least four widths.')
    cite(basis,'4','Common bearing elevation',1,'depth per pad')

    if reg.max_row>97:raise ValueError('requirements exceed register limit')
    matrix=['# Campus feasibility | simulated alternatives','Direct footing costs exclude rig mobilisation, pad-wide dewatering and testing. Pad totals include dewatering and testing.']
    for pad,v in final.items():
        opts=strategies[pad]
        matrix.extend([f'## {pad}',f"Spread USD {opts[0][0]:,.2f}, improved USD {opts[1][0]:,.2f}. Adopt {comparison[pad]['foundation_decision']}. {v['governing_constraint']} controls.",
            '|Unit|Service kip|Net / allowable ksf|Movement in|Sliding FS / e in / uplift FS|Governs|Spread USD|Improved USD|Selected|','|---|---:|---|---:|---|---|---:|---:|---|'])
        for tag,f in v['foundations'].items():
            item=dict(**f,pad=pad,foundation_tag=tag,bearing_depth_in=v['bearing_depth_in'],max_wcm=v['max_wcm'],fc_psi=v['fc_psi'])
            tab.append([item[cell.value] for cell in tab[1]])
            st='column' if 'sliding_fs' not in f else f"{f['sliding_fs']:.3f} / {f['eccentricity_in']:.2f} / {f['uplift_fs']:.2f}"
            matrix.append(f"|{tag}|{structure[pad][tag]['SERVICE_D_PLUS_L'][0]:g}|{f['q_net_ksf']:.4f} / {f['q_allow_net_ksf']:.4f}|{f['settlement_in']:.4f}|{st}|{f['governing_constraint']}|{opts[0][2][tag]:.2f}|{opts[1][2][tag]:.2f}|{f['foundation_type']}|")
    narrative=f"""# Simulation for feasibility review
Use {basis}, the issued site investigation and {ground}. Use the local permit amendment and {period} station series, not the obsolete {old} series. The earlier structural basis, cancelled predecessor manuals and adjacent parcel are inapplicable. Presumptive pressures are prohibited. Deep foundations are outside procurement. Apply the issued load memo instead of hydraulic structure factors.
## Calculation
Each pad uses one common depth. Interpolate boring contacts at drawing stations. Net service pressure = service reaction / area. Use the minimum of Hansen, Vesic and Meyerhof estimates with effective overburden, buoyant unit weight over one footing width and occupancy safety factors from Table 2-3. Check 1 in and 1/500 using 2:1 dispersion and 0.25 ft midpoint layers over max(40 ft,4B), not a mat spring estimate. Treat each footing separately under the closed spacing clarification. Check wall sliding by base friction alone, eccentricity against B/6 and uplift under 0.6 permanent resistance. Screen punching and strip shear at effective depth t minus 4 in. Flexural screening assumes a 0.88d lever arm. Check combined footing detailing separately.
## Procurement
{proposal} sets diameter {params['diameter']} in, treatment {params['minimum']} to {params['maximum']} ft, clear spacing {params['space']} ft, and head stress limit {params['stress']} psf. Use FHWA GEC 13 rigid footing stress ratio {params['ns']}, top stress divided by tested modulus plus lower-layer compression. Use the FHWA GEC 13 section 4.2.1 recommended minimum area fraction {params['area_floor']}. Screen whole piers on a staggered grid in both orientations with the full diameter inside the footing. Confirm field tolerances before detailing. Once the excavation depth exceeds {params['cut']} ft, price full-height side slopes from a base with one foot working space per side, and deduct concrete volume from backfill.
Search widths on the owner grid, connect adjacent feasible settlements by minimum cumulative direct cost, then compare all binary pad portfolios. Treat {', '.join(improved) or 'none'}. {mobilised} rigs at {capacity} pads per rig, including one modulus test per improved pad. Total USD {total:,.2f}. This is a restricted search over preliminary options, not construction approval.
"""
    narrative+=f"""
## Reconciliation
The AHJ Amendment 4 prohibition rules out presumptive values even where the data report gives a preliminary pressure. Use station {station} with {afi} F-days for a {frost} in minimum. The earlier series ({previous} F-days) is superseded under Amendment 3. The binding movement limits are 1 inch total and 1/500 angular distortion under UFC 3-220-01 Change 3 paragraph 2-4.7.1. The data room does not establish approval for a relaxation.
For each improved foundation compare the minimum permitted depth with penetration two feet into the next layer, bounded by the proposal. RFI-011 directs the rigid-footing stress ratio to FHWA GEC 13, section 4.2.1. KGS section 3 supplies pad-specific test stiffness. Check each occupied footing against the clear spacing, integer count and top stress criteria. Keep the lower zone in the settlement calculation.
The alternative of leaving all pads untreated costs USD {price([0]*len(structure)):,.2f}. Improvement prices include platform, production test and installed footage. Mobilisation is charged by whole rigs at USD {rig:,.2f} each. Verify tolerances, bar distribution and the construction sequence before release.
"""
    for p,v in final.items():narrative+=f"\n{p}: {v['occupancy_class']}, FS {v['fs_bearing']}, SO4 {v['sulfate_pct']}%, {v['exposure_classes']}, f'c {v['fc_psi']} psi, w/cm {v['max_wcm']}, kg {descriptions[p][1]} pci.\n"
    def dump(data):return json.dumps(data,allow_nan=False,indent=2)
    def export(w):
        out=io.BytesIO();w.save(out)
        check=openpyxl.load_workbook(io.BytesIO(out.getvalue()))
        assert check.active.max_row==w.active.max_row
        return out.getvalue()
    items={'foundation_geometry.json':dump(dict(project=info,pads=final)),'ground_improvement_plan.json':dump(plan),
        'foundation_schedule.xlsx':export(schedule),'foundation_feasibility_matrix.md':'\n'.join(matrix),
        'constraint_register.xlsx':export(register),'design_basis.md':chr(96)*3+'json\n'+dump(report)+'\n'+chr(96)*3+'\n'+narrative}
    brief=brief_path.read_text()
    assert all(name in brief for name in items)
    assert tab.max_row==1+sum(map(len,structure.values()))
    write_package(dest,items,set(items))
    print(json.dumps(dict(cost=total,pads=len(final),rigs=mobilised,foundations=tab.max_row-1,requirements=reg.max_row-1),allow_nan=False))
