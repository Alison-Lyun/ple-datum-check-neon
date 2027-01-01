# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Export schedule, roof footprints, evidence and five numerical ledgers."""
def cooling_package(root,dest,policy,brief_path):
    data=thermal_data(root)
    plants,models,tables,weatherdata,coeff,docs=data
    water=chemistry(root)
    money=factors(root)
    scope=brief_path.read_text()
    memo=next(v for v in docs.values() if 'H_static (ft)' in v)
    dc=memo[0].split()[0]
    def columns(key):
        return [x.strip() for x in memo[memo.index(key,memo.index('Required keys or columns'))+1].split(' - ')[0].split(',')]
    reg=[['id','document','clause','requirement','value','items_bound']]
    def add(doc,section,rule,value,where='package'):
        reg.append([len(reg),doc,section,rule,value,where])
    wb,db,h,summer,outage,winter,pressure=weatherdata
    if len(h)<40 or abs(sum(h)-8760)>.1:raise ValueError('incomplete annual profile')
    # Extract the controlling and displaced editions from the adoption table.
    use=next(x for x in memo if 'Industrial Water Treatment' in x and 'Adopted' in memo[memo.index(x)+1])
    old=next(x for x in memo if 'Industrial Water Treatment' in x and 'SUPERSEDED' in memo[memo.index(x)+1])
    control=next(x for x in memo if 'Air Conditioning Systems' in x and 'Adopted' in memo[memo.index(x)+1]).split(',')[0]
    response=next(x for lines in docs.values() for x in lines if 'Revision' in x and 'roof' in x and 'superseded' in x and 'governs' in x)
    rev,sheet,discard=re.search(r'Revision (\w+) of (\S+) governs the roof.*?Revision (\w+)',response).groups()
    ts,bs,slope,intercept,silica_limit,min_distance=tables['_engineering']
    basis=['# Heat rejection comparison | simulation only',
           'Hold for engineering review. The search compares discrete flow, reset and equipment options. No global optimality or construction approval is implied.',
           f'CONFLICT 1: ADOPTED {control} 2-4.2.4 | SET ASIDE GSA PBS-P100 5.3.1',
           f'CONFLICT 2: ADOPTED {use.split(",")[0]} {re.findall("[0-9]{4}",use)[-1]} | SET ASIDE {old.split(",")[0]} {re.findall("[0-9]{4}",old)[-1]}',
           f'CONFLICT 3: ADOPTED {sheet} Rev {rev} | SET ASIDE {sheet} Rev {discard}',
           f'{dc} 5.1–5.4. Use the longest airport record. FM-15/16 observations yield {len(h)} bins. Design wet bulb {summer:.2f} F under {control} 2-4.2.4, outage {outage:.2f} F under PBS-P100 5.1.3. 99.6% annual dry-bulb temperature = {winter:.2f} F. Basin heater and heat-traced makeup piping {"required" if winter<=32 else "not required"} under the 32 F threshold. Mean station pressure {pressure:.0f} Pa.',
           f'LOSS-FACTOR for the water ledger, one percent per ten degrees F. Economic costs use approximate saturated-exit air at interpolated enthalpy. WQP sample {water[0]}, dissolved Ca {water[1]}, silica {water[2]}, TDS {water[3]} mg/L. Use WT-01 §4.1 with Table A-2 interpolated at actual design return and pHeq = {slope:g} log10(alkalinity) + {intercept:g}. Confirm treatment limits before release.',
           'Assumptions requiring review include fan cycling, bypass mixing, psychrometrics, reset at the design peak, outage capacity and maintenance access. Validate intake elevations, day-specific discharge and replacement pricing independently.']
    for doc,sec,rule,value in [
        ('GSA PBS-P100','5.3.3.2','Check outdoor intake locations against the roof layout','horizontal screen'),
        ('GSA PBS-P100','Table 5.2','Minimum cooling tower to air intake separation',f'{min_distance:g} ft'),
        (use.split(',')[0],'5-3.2.5','Maximum dissolved silica',f'{silica_limit:g} ppm as SiO2'),
        (use.split(',')[0],'5-3.3','Lowest controlling cycles of concentration','minimum of silica and scaling limits'),
        (use.split(',')[0],'Appendix A','Practical scaling calculation from circulating concentrations','2 pHs minus pHeq'),
        (use.split(',')[0],'A-2.1','Saturation pH','9.30 + A + B - C - D'),
        (use.split(',')[0],'Table A-2','Temperature factor B','interpolated in F'),
        (use.split(',')[0],'A-2.2','Equilibrium pH',f'{slope:g} log10 TA + {intercept:g}'),
        ('WT-01','3','Acid treatment holds circulating alkalinity','constant, independent of cycles'),
        ('WT-01','4.1','Temperature interpolation and closed forms','A, B, C and D'),
        (control,'2-4.2.4','Open tower weather allowance',summer),
        ('GSA PBS-P100','5.1.3','Evaluate loss of one machine',outage),
        ('GSA PBS-P100','5.3.2.3','Variable drives, isolation and basin access','4 ft'),
        ('GSA PBS-P100','5.3.3.11','Avoid galvanised wetted surfaces','stainless'),
        ('23 65 00','2.3','Drift limit','0.002%'),
        ('23 65 00','2.6','Sound limit','102 dBA'),
        ('23 65 00','3.1','Maintain published clearances',sheet+' Rev '+rev),
        (use.split(',')[0],'5-3.4.2','Scaling check','PSI'),
        ('WT-01','2','Dissolved constituents',water[0]),
        ('WT-01','4','Index at hot return','evaluate per plant'),
        ('PW-LTR-014','2','Design-day makeup','24 hours'),
        ('PW-LTR-014','3','Check discharge','review outstanding'),
        ('RFI-031','Response 1','Distinct selection and failure conditions',outage),
        ('EC-01','4','Real discount factor',money[0]),
        ('EC-01','5','Compare in-kind replacement','annual bins'),
        ('EC-01','7','Horizon including construction',money[1]),
        ('UT-01','2','Bill peak demand','12 months')]:
        add(doc,sec,rule,value)
    items={}
    stats={}
    with tempfile.TemporaryDirectory() as folder:
        for name,q,trials in screen(data,water,policy,money):
            n,lim,design,profile,pump,spare,zone,psf,allocation,power=plants[name]
            model=q['model']
            nom,lo,hi,hp,bhp,air,a,b,lbs,_,gap,noise,*_=models[model]
            motor=q['motor']
            flow=q['flow']
            count=q['count']
            pt=q['point']
            app=math.ceil(pt[5]*10)/10
            margins=q['margins']
            gov=min(margins,key=margins.get)
            basis.extend([f'## {name}',f'GOVERNING CONSTRAINT {name}: {gov} (relative margin {margins[gov]:.6f})',
              f'{trials} candidates. {count} × {model}, {flow:.1f} gpm, clearance {gap} ft. Peak {q["peak"]:.2f} of {spare:.2f} kW. Makeup {q["water"]:.1f} of {allocation:.1f} kgal. Estimated savings USD {q["lcc"][-1]:,.0f}. Screening penalty {q["viol"]:.4f}.'])
            for sec,rule,val in [('3','Block load',design),('4','Estimated savings',q['lcc'][-1]),('5.1','Valid station reports','FM-15/16'),('5.2','Wet bulb',summer),('5.3','Weighted hours',sum(h)),('5.4','Freeze threshold',winter),('6.1','Cells per machine',count/n),('6.2','Condenser gpm',flow/n),('6.3','Reserve tons',pt[11]),('6.4','Rated pump flow',pump[0]),('6.5','Staged machines',n),('6.6','Cell wetting',lo),('6.7','Reset offset',q['offset']),('6.8','Water ratio',pt[8]),('6.9','Design approach',app),('6.10','Coincident peak',q['peak']),('7','Balance method','loss-factor')]:
                add(dc,sec,rule,val,name)
            for doc,sec,rule,val in [('VD-01','2','Model and geometry',model),('VD-01','3','Rated limits',(lo,hi)),('VD-01','7','Inlet clearance',gap),('VD-02','MotorData','Efficiency',motor[4]),('VD-03','1','Condenser limits',lim[2:6]),('VD-04','1','Drift class','DE-2'),('PW-LTR-014','1','Annual limit after revisions',allocation),('E-601','Panel schedule','Available kW after adjustments',spare),('S-401','Framing zones','Zone loads',str(psf)),(sheet,'Rev '+rev,'Roof envelope',zone)]:
                add(doc,sec,rule,str(val),name)
            for tag,lines in docs.items():
                if any('as amended' in x for x in lines) and any(x.startswith(name+' - ') for x in lines):add(tag,'1','Amended allowance',allocation,name)
                if any('reduce the spare' in x and memo[memo.index(name)+5] in x for x in lines):
                    add(tag,'Response 1','Retained drives',spare,name)
            if q['cycles']>q['balance'][7] or q['intake']<min_distance:raise ValueError('design margin')
            basis.append(f"{name} | Closest tower edge to an intake perimeter on {sheet} Rev {rev} is {q['intake']:.3f} ft vs {min_distance:g} ft. The design return is {pt[7]:.3f} F, B = {np.interp(pt[7],ts,bs):.5f}. Silica alone permits {silica_limit/water[2]:.3f} cycles. The combined limit is {q['balance'][7]:.4f}. Operate at {q['cycles']:.2f} with PSI {q['balance'][8]:.4f}.")
            book=openpyxl.Workbook()
            book.remove(book.active)
            for tab,key in [('DesignPoint','point'),('OffDesign','off'),('WaterBalance','balance'),('Energy','energy'),('LifeCycleCost','lcc')]:
                ws=book.create_sheet(tab)
                cols=columns(tab)
                values=q[key]
                if key=='off':
                    assert values.shape==(len(h),len(cols)) and np.isfinite(values).all()
                    ws.append(cols)
                    for row in values:ws.append(row.tolist())
                    ws.freeze_panes='C2'
                    ws.auto_filter.ref=ws.dimensions
                else:
                    assert len(cols)==len(values),(tab,len(cols),len(values))
                    for k,v in zip(cols,values):
                        if not isinstance(v,str):assert math.isfinite(v)
                        ws.append([k,v])
                for group in ws.columns:
                    ws.column_dimensions[group[0].column_letter].width=max(17,len(str(group[0].value))+3 if key=='off' else 36)
                    for c in group:
                        if c.row==1 and key=='off' or c.column==1 and key!='off':
                            c.font=openpyxl.styles.Font(color='FFFFFF',bold=True)
                            c.fill=openpyxl.styles.PatternFill('solid',fgColor='194967')
                        elif isinstance(c.value,float):c.number_format='#,##0.0000'
            xls=Path(folder)/('CT_CALC_'+name+'.xlsx')
            book.save(xls)
            assert openpyxl.load_workbook(xls,read_only=True)['OffDesign'].max_row==len(h)+1
            items[xls.name]=xls.read_bytes()
            dwg=ezdxf.new('R2010',units=2)
            space=dwg.modelspace()
            for layer,color in [('M-CTWR-PLAN',3),('M-CTWR-SCHD',7),('G-TBLK',5)]:dwg.layers.add(layer,color=color)
            space.add_text(name+' | REV 1 | SIMULATION ONLY',height=1,dxfattribs={'layer':'G-TBLK'}).set_placement((zone[2],zone[3]-3))
            def fields(tag,keys,values,col):
                assert len(keys)==len(values)
                for i,(k,v) in enumerate(zip(keys,values)):
                    space.add_text(f'{tag} {k} {v}',height=.42,dxfattribs={'layer':'M-CTWR-SCHD'}).set_placement((zone[2]+col*17,zone[3]-6-i*.8))
            fields('PLANT',memo[memo.index('PLANT')+1].split(', '),[count,flow,summer,summer+app,pt[4],app,q['floor'],q['offset'],q['cycles'],4,'LOSS-FACTOR','YES' if winter<=32 else 'NO','YES','YES'],0)
            for j,(x,y,u,v) in enumerate(q['layout'],1):
                space.add_lwpolyline([(x,y),(x+u,y),(x+u,y+v),(x,y+v)],close=True,dxfattribs={'layer':'M-CTWR-PLAN'})
                fields('CT-'+str(j),memo[memo.index('Each cell CT-n')+1].split(', '),[model,flow/count,hp,motor[4],motor[1],motor[2],'DE-2',.002,'SS-304',lbs,noise],j)
            drawing=Path(folder)/('CT_SCHEDULE_'+name+'.dxf')
            dwg.saveas(drawing)
            assert len(ezdxf.readfile(drawing).modelspace().query('LWPOLYLINE'))==count
            items[drawing.name]=drawing.read_bytes()
            stats[name]=[trials,model,round(q['peak'],2),round(q['viol'],5)]
    items['constraint_register.csv']=reg
    items['design_basis.md']='\n\n'.join(basis)
    assert all(k.replace('_'+name+'.','_P.') in scope for name in plants for k in items if k.endswith('_'+name+'.dxf') or k.endswith('_'+name+'.xlsx'))
    write_package(dest,items,set(items))
    print(json.dumps(dict(plants=stats,bins=len(h),status='Preliminary only. Independent verification required.')))
