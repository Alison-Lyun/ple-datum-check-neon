# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Publish one calculated network in tabular, drawing and review formats."""
def wire_package(root,dest,policy,brief_path):
    brief=brief_path.read_text()
    required=set(re.findall(r'(?m)^### \d+\. `([^/`]+\.(?:dxf|md|csv|xlsx))`',brief))
    d=distribution(root/'project')
    selected,ducts,rises,discount,tray_n=optimize(d,policy)
    circuits=d.circuits
    header='circuit description from to install_class length_ft sets size material egc_size raceway_trade_in duct_ids design_current_a corrected_ampacity_a vd_load_a vd_pct cumulative_vd_pct ambient_c ccc governing_constraint ocpd_a system_voltage_v phases power_factor r_ohm_per_kft x_ohm_per_kft drop_v'.split()
    schedule=[header]
    assignments=[['circuit','set','duct']]
    ledger=[['line','quantity','unit','material_usd','labor_usd','amount_usd']]
    totals=defaultdict(float)
    large=set()
    tray=0
    def charge(label,cat,qty,unit,material,labor):
        totals[cat+'_usd']+=material+labor
        totals['material_usd']+=material
        totals['labor_usd']+=labor
        totals['total_usd']+=material+labor
        ledger.append([label,qty,unit,material,labor,material+labor])
    for k,r in circuits.items():
        o=selected[k]
        if d.sizes.index(o.size)>=d.sizes.index('1/0'):large.add(o.size)
        tray+=o.tray
        for j,duct in enumerate(ducts.get(k,[]),1):assignments.append([k,j,duct])
        schedule.append([k,r.desc,r.src,r.dst,r.install,r.length,o.sets,o.size,o.mat,o.egc,o.race,' '.join(ducts.get(k,[])),r.design,o.cap,r.vd,o.pct,o.total,r.ambient,r.ccc,o.reason,r.oc,r.v,r.ph,r.pf,o.res,o.x,o.volts])
        for (cat,qty,unit),pair in zip([('conductor',o.feet,'ft'),('termination',o.sets*2,'set-end'),('raceway',o.sets*r.length if o.race else 0,'ft')],o.ledger):
            if qty:charge(k+' '+cat,cat,qty,unit,*pair)
    if discount:
        savings=[-discount*sum(o.ledger[0][j] for o in selected.values()) for j in range(2)]
        charge('Campus quantity adjustment','conductor',sum(o.feet for o in selected.values()),'ft',*savings)
    ledger.append(['Total',1,'project',totals['material_usd'],totals['labor_usd'],totals['total_usd']])
    assert len(large)<=5 and tray<=.9*d.tray and len(schedule)==1+len(circuits)
    assert math.isclose(sum(x[-1] for x in ledger[1:-1]),totals['total_usd'])
    owner=d.owner
    federal='UFC 3-501-01'
    inside='UFC 3-520-01'
    geo='GEO-4210-T'
    source=next(r for r in circuits.values() if r.service)
    start=source.src+' secondary lugs'
    front=[['parameter','value','unit','source_document','clause']]
    params=[
        ('outdoor_design_dry_bulb_c',d.outdoor,'C',owner,'5.4'),
        ('roof_ambient_c',d.roof,'C',owner,'5.4'),
        ('earth_ambient_c',d.earth,'C',owner,'5.3.2'),
        ('soil_thermal_resistivity_k_m_w',d.soil,'K m/W',geo,'2.2'),
        ('encasement_thermal_resistivity_k_m_w',d.concrete,'K m/W',geo,'2.3'),
        ('solar_irradiance_w_m2',d.sun,'W/m2',owner,'5.4'),
        ('load_factor',1,'fraction',federal,'3-2.3.3'),
        ('termination_allowance_ft',d.end,'ft per end',owner,'4.2.4'),
        ('vd_start_point',start,'location',federal,'3-2.7.4.2'),
        ('vd_limit_feeder_pct',3,'%',federal,'3-2.7'),
        ('vd_limit_branch_pct',3,'%',federal,'3-2.7'),
        ('vd_limit_total_pct',5,'%',federal,'3-2.7'),
        ('mutual_heating_rise_k',max(rises.values(),default=0),'K',owner,'5.3.4'),
        ('tray_sum_od_in',tray,'in',owner,'6.3.2'),
        ('distinct_large_sizes',len(large),'sizes',owner,'3.4.2'),
        ('ampacity_basis','NFPA 70 Article 310 engineering supervision, heat balance and Neher-McGrath','method',owner,'5.1'),
        ('total_usd',totals['total_usd'],'USD',owner,'8')]
    front.extend(params)
    register=[['req_id','document','clause','requirement','value','unit','kind','applies_to','resolution']]
    def add(doc,clause,rule,value,unit,scope,resolution):
        register.append(['R%03d'%len(register),doc,clause,rule,value,unit,'HARD',scope,resolution])
    for k,v,unit,doc,section in params:
        add(doc,section,k.replace('_',' '),v,unit,'network','Applied in front_sheet and coordinated schedule')
    for doc,sec,rule,v,unit,where,how in [
      ('G-001','Note 2','IBC edition',d.ibc,'edition','project','Use adopting document '+d.adopter),
      ('G-001','Note 3','NFPA 70 edition',d.nfpa,'edition','project','Coordinate through '+federal),
      (d.adopter,'Building code','Adoption of IBC',d.ibc,'edition','project','Check edition on G-001'),
      (owner,'1.1','Precedence','most restrictive','rule','project','Apply stricter limit where overlapping'),
      (owner,'1.2','Revision control',owner,'revision','project','Excluded superseded prints'),
      (owner,'2.1','Continuous feeder factor',125,'%','feeders','Compare with protection rating'),
      (owner,'2.1','General branch minimum','breaker','A','branches','Use device as floor'),
      (owner,'2.1.1','Equipment sizing factor',125,'%','special loads','Base on rated load without inrush floor'),
      (owner,'2.2','Service capacity',source.design,'A',source.k,'Use switchboard bus'),
      (federal,'3-2.3.3','Service bus basis',source.design,'A',source.k,'Bus exceeds main device rating'),
      (owner,'2.3','Service drop load',source.vd,'A',source.k,'Use device reading'),
      (owner,'3.1','Conductor insulation','XHHW-2','type','phase','Use wet rated cable'),
      (owner,'3.2','Ground material','CU','material','EGC','Copper only'),
      (inside,'3-6.3.1','Aluminium minimum','4','AWG','AL','Exclude smaller conductors'),
      (inside,'3-6.3.1','Minimum phase size','12','AWG','all','Use catalogue lower bound'),
      (owner,'3.3','Terminal limits','equipment schedule','listed','both ends','Intersect lug sizes and positions'),
      (owner,'3.4.2','Stock size cap above #1',5,'sizes','network','Binary catalogue choice'),
      (owner,'3.4.4','Parallel minimum','1/0','AWG','parallel','Screen before selection'),
      (owner,'3.4.4','Parallel maximum',6,'sets','network','Also enforce terminal counts'),
      (owner,'4.2.4','Plan measurement','polyline','ft','all','Sum each routed segment'),
      ('E-618','Riser','Vertical measurement','rise','ft','all','Sum indicated rise and drop once'),
      (owner,'4.6.3','Locked rotor drop',15,'%','fire pump','Test with inherited drop'),
      (owner,'4.6.3','Running drop',5,'%','fire pump','Test cumulative path'),
      (owner,'5.2','Ambient derating',90,'C','interior','Use square root correction'),
      (inside,'3-6.3.2','Ambient floor',25,'C','interior','Use higher routing temperature'),
      ('M-501-C','Note 3','Ceiling ambient',d.ceiling,'C','interior','Use ceiling route except hotter rooms'),
      ('M-501-C','Note 1','Mechanical ambient',d.hot,'C','mechanical','Use maximum traversed room'),
      (owner,'5.3','Duct ampacity','Neher-McGrath','method','banks','Include envelope correction'),
      (owner,'5.3.1','Insulation resistivity',3.5,'K m/W','banks','Radial thermal resistance'),
      (owner,'5.3.1','Duct wall resistivity',6,'K m/W','banks','Use duct diameter ratio'),
      (owner,'5.3.3','Equivalent diameter','equal area','method','banks','Use outside envelope dimensions'),
      (owner,'5.3.4','Heating current','connected','A','banks','Divide by set count'),
      (owner,'5.4','Tray grouping',tray_n,'CCC','roof','Group all exposed phases'),
      (owner,'5.5','Terminal threshold',100,'A','all','60 C through threshold and 75 C above, capped by lugs'),
      (owner,'5.6','AC resistance basis',75,'C','all','Steel indoors, nonmetallic elsewhere'),
      (federal,'3-2.7.4.3.1','Device load',100,'%','feeders','Nominal device current'),
      (federal,'3-2.7.4.3.2','Transformer primary losses',6,'%','primary','Include loss allowance'),
      (federal,'3-2.7.4.3.2','Motor drop current','FLA','A','motors','Use branch drop allowance'),
      (federal,'3-2.7.4.3.3','Receptacle load',80,'%','receptacles','Apply to device capacity'),
      (federal,'3-2.7.4.5.3','Secondary drop carryover','no reset','rule','transformer','Inherit primary percentage'),
      (owner,'5.7','EGC sizing','250.122','table','all','Scale area on voltage upsizing'),
      ('NFPA 70','250.122(B)','EGC adjustment','proportional','cmil','upsized conductors','Round up to available size'),
      (owner,'6.1','Fill ceiling',40,'%','conduits','Use insulated diameters'),
      (owner,'6.1','Jam avoidance','2.8 to 3.2','ratio','three conductors','Exclude jam band'),
      (owner,'6.2','Duct occupancy',1,'set','banks','Exclude reserved ducts'),
      (owner,'6.3.2','Tray fill ceiling',90,'%','tray','Include grounding conductors'),
      ('26 05 19','1.3','Basis of design','Cascadia','vendor','all','Use issued engineering data'),
      ('26 05 19','3.1','Parallel runs','identical','sets','parallel','Separate pathways'),
      ('26 05 33','2.3','Tray width',d.tray,'in','roof','Check summed OD'),
      ('26 05 33','3.2','Duct reservations','available','status','underground','Use positions on E-619'),
      ('26 24 16','2.6','Existing procurement','fixed','device','all','Keep schedule ratings'),
      ('Cascadia Wire','4.4','Reference conduit','table','in','interior','Never reduce below reference size'),
      (owner,'8','Campus discount',discount*100,'%','conductor','Separate ledger adjustment')]:
        add(doc,sec,rule,v,unit,where,how)
    summary=dict(codes_of_record=dict(nfpa70_edition=d.nfpa,ibc_edition=d.ibc,adopted_by=d.adopter,precedence='most restrictive requirement governs'),
        environment={r[0]:r[1] for r in params[:6]},sources={r[0]:r[3]+' '+r[4] for r in params[:6]},
        voltage_drop=dict(start_point=start,transformer_reset=False,feeder_chain_pct={k:selected[k].total for k,r in circuits.items() if r.feed},branch_limit_pct=3,total_limit_pct=5),
        cost=dict(totals),duct_assignment=ducts,mutual_heating_rise_k=rises)
    notes=['```json',json.dumps(summary,indent=2),'```','','# Coordination simulation | hold for review',
        f'{d.project} | NFPA 70 ({d.nfpa}) and IBC ({d.ibc}) via {d.adopter} and {federal}. G-001 and {owner} apply the most restrictive requirement. Superseded revisions excluded.',
        f'{source.k} is sized on the {source.design} A bus. Drop starts at {start} at {source.vd} A. Carry upstream percentages through every transformer. The longest feeder budget used is {max(selected[k].total for k,r in circuits.items() if r.feed):.3f}% of 3%. Branches retain at most 3% and must also stay within 5% overall.',
        f'Outdoor {d.outdoor} C from maximum daily normal, roof {d.roof} C including film. Earth {d.earth:.2f} C from mean plus 3 K. Use GEO thermal backfill {d.soil} rather than native soil, concrete {d.concrete} K m/W. Mechanical coordination overrides the 25 C floor. Solar load {d.sun} W/m2.',
        'Parallel sets share one specification. Price copper against aluminium from #4 upward. Use XHHW-2 with green copper THHN/THWN-2 grounds. Large stock: '+', '.join(sorted(large))+'.',
        f'Conductor quantity {sum(o.feet for o in selected.values())} ft including grounds. Price adjustment {100*discount:.1f}%. Material USD {totals["material_usd"]:.2f}, labour USD {totals["labor_usd"]:.2f}, total USD {totals["total_usd"]:.2f}.',
        'Screened discrete options. Duct placement minimizes maximum modelled neighbour heating for each trial within a bounded search. Catalogue optimization is conditional on those thermal estimates. Verify terminal compatibility, protection, grounding and actual field routes independently before reliance.']
    for bank,b in d.banks.items():
        notes.append(f'{bank} has {len(b.pos)} available ducts. '+', '.join(f'{k} in {"/".join(ducts[k])}, peak mutual rise {rises[k]:.2f} K' for k in ducts if circuits[k].bank==bank))
    for k,r in circuits.items():
        if r.feed:
            children=sum(k in item.path and not item.feed for item in circuits.values())
            notes.append(f'{k} to {r.dst} spends {selected[k].total:.3f}% cumulatively, inherited by {children} downstream branch-equivalent circuits.')
    items={'wire_schedule.csv':schedule,'design_basis.md':'\n'.join(notes)}
    def book(name,sheets):
        w=openpyxl.Workbook();w.remove(w.active)
        for title,rows in sheets:
            tab=w.create_sheet(title)
            for row in rows:tab.append(row)
            tab.freeze_panes='B2';tab.auto_filter.ref=tab.dimensions
            for col in tab.columns:
                tab.column_dimensions[col[0].column_letter].width=min(74,max(len(str(c.value)) for c in col)+4)
                col[0].font=openpyxl.styles.Font(color='FFFFFF',bold=True)
                col[0].fill=openpyxl.styles.PatternFill('solid',fgColor='174963')
                for cell in col[1:]:
                    if isinstance(cell.value,float):cell.number_format='#,##0.0000'
        buf=io.BytesIO();w.save(buf)
        items[name]=buf.getvalue()
        assert openpyxl.load_workbook(io.BytesIO(items[name]),read_only=True).sheetnames==[x[0] for x in sheets]
    book('calc_book.xlsx',[('front_sheet',front),('duct_assignment',assignments),('cost_ledger',ledger)])
    book('constraint_register.xlsx',[('requirements',register)])
    sheet=next(x for x in required if x.endswith('.dxf'))
    with tempfile.TemporaryDirectory() as tmp:
        doc=ezdxf.new('R2010',units=2);m=doc.modelspace()
        for layer,clr in [('G-TTLB',3),('E-SCHD',7),('E-GRID',8)]:doc.layers.add(layer,color=clr)
        m.add_text(f'{d.project} | {sheet.split("_")[0]} | WIRE SCHEDULE | SIMULATION - NOT FOR CONSTRUCTION',height=2,dxfattribs={'layer':'G-TTLB'}).set_placement((0,5))
        lines=[[str(round(v,5)) if isinstance(v,float) else str(v) for v in row] for row in schedule]
        widths=[max(len(v) for v in col)+2 for col in zip(*lines)]
        for i,row in enumerate(lines):
            text=' '.join(s.ljust(width) for s,width in zip(row,widths))
            m.add_text(text,height=.7,dxfattribs={'layer':'E-SCHD'}).set_placement((0,-i*2))
            m.add_line((0,-i*2-.4),(sum(widths)*.87,-i*2-.4),dxfattribs={'layer':'E-GRID'})
        path=Path(tmp)/sheet
        doc.saveas(path)
        assert len(ezdxf.readfile(path).modelspace().query('TEXT[layer=="E-SCHD"]'))==len(schedule)
        items[sheet]=path.read_bytes()
    write_package(dest,items,required)
    print(json.dumps(dict(circuits=len(selected),stock=len(large),max_drop=max(o.total for o in selected.values()),installed=totals['total_usd'],review='simulation only')))
