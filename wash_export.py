# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Emit the commissioning log, linked source clauses and an activity-level resource plan."""
def constraints(root,lab,fleet,circuits):
    reg=[['id','document','clause','requirement','value','items_bound']]
    def bind(doc,key,topic,value,items='all circuits'):
        reg.append([f'R{len(reg):03}',doc,key,topic,value,items])
    for path in root.glob('specs/*.docx'):
        if 'Domestic' in path.name:continue
        text=office(path)
        for clause,title in re.findall(r'(?m)^(\d+\.\d+) +([^\n]+)',text):
            para=text.split(clause,1)[-1].split(title,1)[-1]
            para=re.split(r'\n\d+\.\d+ +',para)[0]
            bind(path.stem[:8].replace('_',' '),clause,title,' '.join(re.findall(r'\b\d+(?:\.\d+)?(?:e-\d+)?\b',para))[:230])
    for clause,topic,value in [
        ('5-3.7','Suspension velocity','3.28 ft/s'),('5-3.7','Active polyacrylate','4-5 ppm'),
        ('5-7.3.2.2','Circulate cleaner','24 hours'),('5-7.3.2.2','Recirculate and sample','30 minutes'),
        ('5-7.3.2.2','Conductivity deviation','10 percent'),('5-7.3.2.2','pH window','7.5 to 8.5, tolerance 0.3'),
        ('5-7.3.2.4','Apply film criteria','Tables 5-14 and 5-15'),('Table 5-14','TTA for copper','10 ppm, pH 6.5-7.9, 14-21 days'),
        ('Table 5-15','Silicate film','40-50 ppm SiO2, pH 7.5-8.5, 14-21 days'),
        ('6-2.2.2','Exclude nitrite above chloride plus sulfate threshold','800 ppm'),
        ('6-2.2.5','Soften hard supply','250 ppm as CaCO3'),('6-2.2.5','Polysilicate maintenance','80-100 ppm SiO2, pH 7.5-8.9'),
        ('6-2.2.5','Copper protection','10 ppm TTA'),('Table 6-3','Total aerobic bacteria','<1000 CFU/mL')]:
        bind('UFC 3-230-13',clause,topic,value)
    for doc,clause,topic,value in [
        ('SW-01','1','Daily allocation',lab['meter']),('SW-01','2','Truck limit',lab['truck']),('SW-01','3','Fleet and shifts',', '.join(fleet)),
        ('SI-04','1','Main flushing',str(lab['limits'])),('SI-04','2','Isolation',str(lab['limits'])),
        ('SI-05','1','Delivery hours',str({s:v['arrival'] for s,v in fleet.items()})),
        ('SW-02','Results','Conductivity',lab['cond']),('SW-02','Results','pH',lab['ph']),('SW-02','Results','Hardness',lab['hardness']),
        ('SW-03 Rev B','2','Metered programme maximum',lab['cap']),('SW-03 Rev B','3','Local limits carried forward',f"{lab['lo']}-{lab['hi']} pH, {lab['hot']} F"),
        ('RFI-031','Response','Haul rate per kgal',lab['haul']),('RFI-022','Response','Fill riser','galvanized'),
        ('VD-05','Temporary basket strainer','Pressure loss',f"{circuits[0]['loss']} ft at {circuits[0]['rated']} gpm, {circuits[0]['mesh']} mesh" ),('VD-05','Temporary lay-flat hose','Length',circuits[0]['hose_run']),
        ('VD-06','Note 1','Round purchases','whole packages'),('VD-06','Note 3','Spent properties','cleaner dependent'),
        ('VD-06','Note 4a','Cleaner quantity','system volume'),('VD-07','Section 8','Transfer controls','splash protection'),
        ('40 CFR 403','403.5','Pretreatment','No prohibited streams'),('29 CFR 1910.1200','(e)','Hazard communication','written program'),
        ('29 CFR 1910.1200','(f)','Container identification','labels'),('29 CFR 1910.1200','(g)','SDS','available each shift'),
        ('29 CFR 1910.1200','(h)','Training','before work'),('DOE-HDBK-1012/3-92','Fluid Flow','Friction head','Darcy-Weisbach')]:
        bind(doc,clause,topic,value)
    for name,ceiling in lab['metals'].items():
        bind('SW-03 Rev B','3','Point limit mg/L for '+name,ceiling,'cleaning discharge')
    bind('C-101','SF-1','Daily softened turnover makeup after regeneration, gal',lab['soft'])
    for s,d in fleet.items():
        doc=next(f.name[:5] for f in root.glob('vendor_data/*Skid*.pdf') if s[:-2] in f.name)
        bind(doc,'Performance',s+' duty points',str(d['curve'].tolist()))
        bind(doc,'Electrical and mechanical',s+' load',d['load'])
        bind(doc,'Commercial',s+' day rate',d['rental'])
    source=office(next(root.glob('site/*Availability*.docx')))
    crew=int(lookup(r'No more than (\d+) crews',source))
    hours=int(lookup(r'shift, of (\d+) hours',source))
    bind('01 91 13','1.7','Simultaneous commissioning crew limit',crew,'schedule')
    bind('SW-01','3','Crew cap',crew,'schedule')
    bind('SW-01','3','Shift length in hours',hours,'schedule')
    bind('SW-01','3','Dollars per attended shift',lab['shift'],'schedule')
    bind('SW-01','3','Concurrent assignments per crew or skid',1,'schedule')
    for skid,info in fleet.items():
        bind('SI-05','1','Earliest start from mobilisation (h)',info['arrival'],skid)
    book=openpyxl.load_workbook(next(root.glob('commissioning/*Milestone*.xlsx')),data_only=True)
    sheet=book.active
    for k,desc,day,prior,*_ in list(sheet.values)[1:]:
        bind('CX-01',k,desc,day)
        bind('CX-01',sheet.title,k+' deadline in days',day,desc)
        if prior and prior!='-':bind('CX-01',k,'Predecessor',prior,desc)
    book.close()
    for r in circuits:
        for doc,k,topic,value in [('M-601',r['leg'],'Governing ID',r['diam']),('M-603',r['tag'],'Tie in',r['location']),('M-602','Isolation and Bypass Provision','Bypass',','.join(r['bypass']) or 'none'),('SW-04',r['location'],'Power kW',r['maxkw']),('CX-02',r['tag'],'Chart filed',str(r['tested']))]:
            bind(doc,k,topic,value,r['key'])
    return reg

def wash_package(root,dest,mode,source):
    fleet,lab=operating_data(root)
    site=ezdxf.readfile(next(root.rglob('C-101*.dxf'))).modelspace()
    notes=' '.join(e.dxf.text for e in site if e.dxftype() in ('TEXT','MTEXT'))
    grains=lookup(r'CAPACITY ([\d,]+) GRAINS',notes)
    lab['soft']=math.floor(grains*17.1/lab['hardness'])
    circuits=list(trace_circuits(root,fleet,mode))
    chem,products=treatments(root,lab,circuits)
    res,events,effluent,sewer=plan_jobs(root,circuits,lab,fleet,chem,products,mode)
    flush=['circuit_id stage skid_id skids_parallel flow_gpm governing_segment governing_id_in velocity_fps reynolds required_head_ft skid_head_avail_ft duration_h circuit_volume_gal system_volume_gal passes water_source water_volume_gal discharge_route discharge_volume_gal discharge_ph discharge_temp_f test_pressure_psig protection turnover_method'.split()]
    doses=['circuit_id stage program product_id active_species target_ppm basis_volume_gal product_quantity product_unit packages ph_target_lo ph_target_hi hold_days source_doc source_clause'.split(),*chem]
    checks=['circuit_id gate parameter method sample_point_tag threshold_op threshold_value units basis_doc basis_clause'.split()]
    timeline=['activity_id circuit_id stage predecessor_ids start_h finish_h skid_id crew_id water_draw_gal'.split()]
    last={}
    occupied=defaultdict(float)
    draw=defaultdict(float)
    links=res["cascade"]
    rinse_end={}
    for c,stage,a,b,skid,volume in sorted(events,key=lambda e:e[2]):
        act=f'A{len(timeline):03}'
        pred=last.get(c,'')
        if stage=='DRAIN_RINSE':
            if c in links and c not in rinse_end:pred+=','+rinse_end[links[c]]
            rinse_end[c]=act
        timeline.append([act,c,stage,pred,a,b,skid,'Crew-1' if stage!='HOLD' else '',volume])
        occupied[c,stage]+=b-a
        draw[c,stage]+=volume
        last[c]=act
    site_margin=1-res['discharge_profile']['sewer_gal']/lab['cap']
    water_margin=min(1-v/(lab['limits'].get(d,lab['meter'])+lab['truck']) for d,v in res['water_profile'].items())
    memo=['# Closed circuit commissioning study','Simulation only. Hold field release for review and permit confirmation.',
        '## Document decisions',
        'Use current IFC piping and current UFC 3-230-13. Exclude cancelled UFC 3-240-13FN, earlier isometrics and withdrawn P&IDs. Follow the closed loop paragraphs over the system selection table. Cooling tower operating targets do not govern. RFI-022 confirms the galvanized riser.',
        f"SW-02 shows hardness {lab['hardness']} mg/L as CaCO3. Check conductivity on delivery and soften turnover makeup. Avoid nitrite given elevated combined chloride and sulfate. Use polysilicate for mixed metals including aluminium, add TTA for wetted copper. A dry fin is excluded. Apply 23 25 16 system volume for doses and only connected volume for displacements.",
        '## Sequence and controls',
        'Accept a prior test only with filed chart. Retest missing evidence under 23 21 16 and record witness, pressure stability and leakage. Isolate vulnerable components and fit full-size bypass spools. Verify temporary pressure ratings before enabling pumps. Confirm individual valve positions and flow balance. Log minimum leg velocity, Reynolds number and skid head at equal parallel flow. Use Colebrook friction with fitting lengths on single-leg lines. Do not extrapolate curves.',
        'Drain after the first displacement. Circulate cleaner for 24 occupied hours. Clean the temporary basket at every drain. Rinse with fresh makeup until conductivity, clarity, suspended solids and pH pass while circulating. Transfer only after completed rinse and positive acceptance checks. Segregate a single final effluent batch in a portable holding tank. Log donor and receiver and use the transferred volume for the first receiver displacement. Stop and replan for failed samples. Retain the last displacement, add the film charge and recirculate for 30 minutes. Where copper requires azole, apply the overlapping film range 7.5 to 7.9 under Section 3.8 (UFC Tables 5-14 and 5-15). Hold for 14 days. Restore isolated equipment, top up, recirculate and sample. Verify residual, water quality and monthly controls. Remove temporary strainers before handover and close the prefunctional checklist.',
        f"SW-03 Rev B supersedes the earlier volume in RFI-031. Reserve at least one percent below {lab['cap']} gal. Batch-test pH, temperature, metals and solids before metered discharge at MH-14. Divert off-spec batches and excess to permitted tanker disposal at the yard. No storm or surface discharge. SI-04 overrides normal meter supply. SI-05 delays equipment release.",
        '## Safety',
        'The site supervisor must keep the written hazard communication program available at the workplace, with a list of all hazardous chemicals. Maintain an on-site SDS for every product. Inventory each chemical and coordinate contractor training before assignment and at new hazards. Check original and secondary container labels, identifiers, signal words, pictograms and precautions. Make safety data sheets (SDS) accessible each shift. Follow VD-07 for chemical-resistant gloves and apron, splash goggles and face shield. Verify eyewash and quick-drench shower within 10 seconds. Stop work on spills, isolate the area, notify the supervisor and follow the product SDS and emergency response plan. Record first aid and arrange medical review.',
        '## Circuit margins']
    sds=text_pdf(next(root.glob('vendor_data/*SDS*.pdf')))
    memo.extend(['Written hazard communication program (29 CFR 1910.1200).',
        'Maintain a written hazard communication program on site under 29 CFR 1910.1200. Keep safety data sheets (SDS) on site and readily accessible to employees on every shift. Review chemical inventory with subcontractors before work. Keep labels on all containers including secondary containers. Check each product identifier against its SDS, signal word, hazard statements, pictograms, supplier and precautionary statements. Train workers on detection, exposure controls and emergency procedures before first use and when new hazards arise.'])
    for product in sorted({row[3] for row in chem}):
        entry=sds.split('SAFETY DATA SHEET - '+product,1)[1].split('SAFETY DATA SHEET -',1)[0]
        hazard=entry.split('Hazard identification:',1)[1].split('Section',1)[0].strip()
        memo.append(f'SDS for {product} (VD-07). Keep the {product} safety data sheet on site at the mixing point. Verify the container label shows {product} and matches the SDS before handling. Section 2. {hazard} Check section 8 for exposure controls and section 4 for first aid before transfer.')
    memo.append('Safety data sheets must be readily accessible on site throughout each work shift. Label all containers, including secondary containers, before use. Keep original labels legible. The supervisor will brief other employers on SDS access, precautions and labeling, and record training before non-routine work or opening unmarked pipes.')
    memo.extend(['## Turnover',
        f"C-101 SF-1 regenerates overnight. Limit softened turnover makeup to {lab['soft']} gal/calendar day from {grains:g} grains at 17.1 mg/L per grain/gal. Use construction water for initial displacement and rinse. Reserve softened supply for final makeup. Hold for confirmation of water tests.",
        'After hold restore all bypassed devices with fine protection. Set turnover flow separately to respect component pressure drops and skid curves. Segregate contaminated cleaner and associated rinse to licensed haulage.'])
    for r in circuits:
        key=r['key']
        pumped='+'.join(r['skids'])
        protection=f"{r['mesh']} mesh strainer ({r['opening']} micron). Temporary bypass " +(', '.join(r['bypass']) or 'none')
        margins={'skid head':min(1-r['head']/r['available'],1-r['turn'][3]/r['turn'][4]),'rinse conductivity':1-r['endpoint']/(1.1*lab['cond']),'discharge volume':site_margin,'daily water allocation':water_margin,'temporary power':1-r['power']/r['maxkw']}
        binding=min(margins,key=margins.get)
        memo.append(f"GOVERNING CONSTRAINT {key}: {binding} (margin {margins[binding]:.8f})")
        memo.append(f"{key} lines {', '.join(r['lines'])}. "+('Chart on file.' if r['tested'] else 'Missing pressure chart. Repeat hydrotest.')+f" {r['passes']} rinse volumes at efficiency {r['eta']} give {r['endpoint']:.2f} microS/cm. "+', '.join(f'{k} {v:.5f}' for k,v in margins.items()))
        memo.append(f"Use a separate hydrostatic test pump, never the rented circulation skid. Test basis {r['pressure']} psig for {r['test_h']} h against {r['rating']} psig limit. Portable holding tanks are included in mobilisation. Hydro pump and fine filtration are included in mobilisation. Verify {lab['water']} F against connected equipment limits before release.")
        memo.append(f"Strainer {r['mesh']} mesh per skid. Before restoring bypasses provide fine filtration to {r['fine']} micron or finer. Check differential pressure and remove temporary screens at TM-4. "+'; '.join(r['record']))
        if key in links:memo.append(f"Receive {r['vf']:.3f} gal from {links[key]} for {key}. No other transfer into this circuit.")
        for name,(value,limit) in r['screen'].items():
            action='Require tanker' if value>limit else 'Confirm by sampling'
            memo.append(f"{key} spent cleaner: {name} {value} mg/L (VD-06 Note 3), limit {limit} mg/L under SW-03 Rev B clause 3. {action}.")
        for c,stage in occupied:
            if c!=key:continue
            on=stage not in ('HOLD','HYDRO')
            data=[pumped,len(r['skids']),r['flow'],r['leg'],r['diam'],r['velocity'],r['reyn'],r['head'],r['available']] if on else ['']*9
            if stage=='FINAL_FILL':
                q,v,reyn,head,avail=r['turn']
                data=[pumped,len(r['skids']),q,r['leg'],r['diam'],v,reyn,head,avail]
            passes={'DRAIN_RINSE':r['passes'],'INITIAL_FLUSH':1}.get(stage,'')
            eff=effluent.get((c,stage),0)
            route=('SEWER' if (c,stage) in sewer else 'HAUL') if eff else 'NONE'
            ph=r['spent'] if stage=='CHEM_CLEAN' else lab['ph']
            flush.append([c,stage,*data,occupied[c,stage],r['vf'],r['vs'],passes,'CASCADE_FROM:'+links[c] if stage=='DRAIN_RINSE' and c in links else 'MAKEUP',draw[c,stage],route,eff,ph if eff else '',lab['water'] if eff else '',r['pressure'] if stage=='HYDRO' else '',(f"fine filter {r['fine']} micron, {r['mesh']} mesh strainer" if stage=='FINAL_FILL' else protection if on else ''),'RETAIN_AND_TOP_UP'])
        def criterion(gate,param,method,op,val,units,clause):
            sewer_test=gate=='DISCHARGE'
            checks.append([key,gate,param,method,'MH-14' if sewer_test else 'DV-'+key+'-01',op,val,units,'SW-03 Rev B' if sewer_test else 'UFC 3-230-13',clause])
        criterion('RINSE','conductivity','conductivity meter','<=',1.1*lab['cond'],'microS/cm','5-7.3.2.2')
        for op,val in [('>=',7.5),('<=',8.5)]:criterion('RINSE','pH','pH meter',op,val,'pH','5-7.3.2.2')
        criterion('PASSIVATION','inhibitor residual SiO2','silica colorimetry','>=',40,'ppm','Table 5-15')
        criterion('DISCHARGE','pH','pH meter','>=',lab['lo'],'pH','3')
        criterion('DISCHARGE','temperature','thermometer','<=',lab['hot'],'degF','3')
        criterion('TURNOVER','maintenance inhibitor residual SiO2','silica colorimetry','>=',80,'ppm','6-2.2.5')
        criterion('TURNOVER','total aerobic bacteria','certified laboratory report','<=',1000,'CFU/mL','Table 6-3')
    items={'flush_plan.csv':flush,'chemistry_plan.csv':doses,'acceptance_matrix.csv':checks,'schedule.csv':timeline,'resources.json':json.dumps(res,indent=2),'constraint_register.csv':constraints(root,lab,fleet,circuits),'MOP.md':'\n\n'.join(memo)}
    write_package(dest,items,set(re.findall(r'`([\w]+\.(?:csv|json|md))`',source.read_text()))-{source.name})
    print(json.dumps(dict(circuits=len(circuits),activities=len(events),expense=res['cost']['total_usd'],margin=site_margin)))
