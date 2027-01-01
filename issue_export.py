# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Evidence-backed issue register and coordinated drawing exports."""
def authority(p):
    files=[f for f in p.glob('standards/*.pdf')]
    excluded={'superseded':'earlier edition','cancelled':'withdrawn','legacy':'different owner','drchecks':'not adopted for this review'}
    active=[]
    rejected=[]
    for f in files:
        why=next((why for word,why in excluded.items() if word in f.stem.lower()),None)
        if why:rejected.append(f.stem.replace('_',' ')+' - '+why)
        else:active.append(f)
    wb=openpyxl.load_workbook(next(p.glob('templates/*register*.xlsx')))
    sheet=wb.active
    sheet.delete_rows(2,sheet.max_row)
    def rule(doc,key,what,value,unit,scope,why):
        sheet.append([f'RQ-{sheet.max_row:03d}',doc,key,what,value,unit,'hard',scope,why])
    def record(prefix,requirements,scope):
        f=next(f for f in active if f.name.startswith(prefix))
        with pdf.open(f) as d:body=' '.join(' '.join(pg.get_text() for pg in d).split())
        for key,line in requirements.items():
            if key not in body:continue
            if key=='12-3.5.1':
                for limit,unit in re.findall(r'maximum of (\d+)\s*(Mb|sheets)',body,re.I):
                    rule(f.name,key,line,int(limit),unit,scope,'Test both caps before accepting a PDF bundle.')
            elif key=='12-3.6.1':
                rule(f.name,key,line,', '.join(dict.fromkeys(re.sub(r'\s','',x) for x in re.findall(r'Z-\s*ANNO-REV[CS]',body))),'layer',scope,'Owner convention takes precedence for the issue plots.')
            else:
                rule(f.name,key,line,None,None,scope,'Use current criteria for '+scope)
        return body
    fc=record('fc_',{'2-5':'Require professional registration in the relevant field','12-3.3.4':'Apply owner criteria ahead of generic CAD conventions','12-3.5.1':'Limit PDF volume and page count','12-3.5.2':'Bookmark delivered sheets','12-3.5.2.1':'Keep each discipline together','12-3.5.5':'Identify final plots by work order','12-3.5.6':'Attach change identifiers to filenames','12-3.6.1':'Reserve Z layers for record drawings only','12-4':'Check signatures','12-4.1':'Separate checking initials and match professional seal to discipline','18-1':'Manage solicitation changes','18-3':'Assign sequential padded amendment numbers','18-4':'Include cost breakdown','18-5':'Use continuation format','18-5.1':'Synchronize drawing list, index and revision notes','Figure 18-1':'Separate added and replaced sheets'},'all packages and plots')
    cap=tuple(int(re.search(r'maximum of (\d+)\s*'+unit,fc,re.I)[1]) for unit in ('Mb','sheets'))


    cad=record('aec_cad',{'2.4.4':'Use discipline, type and sequence','2.4.4.1':'Supplement only for insertion','2.4.4.2':'Sort by discipline with notes first','Table 2-3':'Map discipline order','Table 2-4':'Select type by dominant view'},'sheet index and callouts')
    layers=list(dict.fromkeys(re.findall(r'G-ANNO-REV[CS]',cad)))
    for layer in layers:
        rule(next(f.name for f in active if f.name.startswith('aec_cad')),'4.2.1','General annotation layers for design issues',layer,'layer','amendments','Use the Appendix assignments for solicitation changes. Record drawings have separate owner layers.')
    record('aec_graphics',{'2.1.8':'Preserve revision history','2.1.9':'Check responsible initials','7.1':'Distinguish amendments from post-award modifications','7.2':'Cloud and triangular indicator for revisions','7.3':'Fill 8 lines upwards before uniform overflow treatment','Figure 7-3':'Replace oldest history','Figure 7-4':'Allow spill above row 8'},'revision blocks')
    record('er_1165',{'5.8.2':'Backcheck before closing','5.8.3':'Verify four parts','5.8.3.1':'Identify concern','5.8.3.2':'Verify technical basis','5.8.3.3':'Record severity','5.8.3.4':'Assess proposed action','5.8.5':'Distinguish preferences from correction directives','5.8.7':'Document disposition','5.8.7.1':'Record agreement','5.8.7.2':'Explain resolution','5.8.7.3':'Trace all affected locations','5.9.1':'Escalate unresolved questions','5.9.1.2':'Respect elevated closure'},'all comments')
    record('erdc_',{'Markups':'Resolve red deletions, green additions and blue questions','Review of Markups':'Verify current annotation evidence'},'all markups')
    reg=record('er_415',{},'backcheck schedule')
    ad=int(re.search(r'started (\d+) calendar days prior to advertising',reg,re.I)[1])
    post=int(re.search(r'about (\d+) calendar days allowed for back checking',reg,re.I)[1])
    standard=next(f.name for f in active if f.name.startswith('er_415'))
    rule(standard,'6.g','Reserve a pre-release review interval',ad,'calendar days','Pre-advertisement corrections','Use the advertisement milestone before the solicitation goes live.')
    rule(standard,'6.e(4)','Allow time for reviewers to backcheck corrections',post,'calendar days','Amendment planning','Planning duration for a multidisciplinary review. Close all comments before opening under 6.g.')
    rule(standard,'6.g','Resolve open items before opening bids',None,None,'All issues','Track the applicable deadline for each solicitation.')
    return wb, active, rejected, cap, layers, cad, (ad,post)
def finish_register(wb,p,memo,fees):
    sheet=wb.active
    schedule=next(p.glob('correspondence/*rate*.xlsx'))
    rates=openpyxl.load_workbook(schedule,data_only=True)['PRODUCTION RATES']
    for i,row in enumerate(rates.values,1):
        name,basis,value,unit=row[:4]
        if not isinstance(value,(float,int)) or not unit:continue
        ref=f'{rates.title}!C{i}'
        sheet.append([f'RQ-{sheet.max_row:03d}',schedule.name,ref,name,value,unit,'hard',basis,'Apply the issued project rate to the actual quantity.'])
    doc=next(p.glob('correspondence/*memo*.docx'))
    for key,amount,unit in zip(('Linear extension allowance','Quadratic extension allowance'),fees,('USD/day','USD/day²')):
        clause=re.search(r'(\d+)\.\s+Schedule extension cost',memo,re.I)
        if clause:sheet.append([f'RQ-{sheet.max_row:03d}',doc.name,clause[1],key,amount,unit,'hard','Overdue packages','Charge only the positive delay against the controlling milestone.'])
    buf=io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

def review_package(root,dest,mode,source):
    p=root/'project'
    wb,active,rejected,cap,layers,cad,windows=authority(p)
    current=[]
    for f in active:
        stem=f.stem.upper()
        edition=re.search(r'_R(\d+)_(\d+)_SR_(\d+)_(\d+)',stem)
        if edition:
            major,minor,yr,no=edition.groups()
            title='A/E/C '+stem.split('_')[1]+' Standard Release '+major+'.'+minor+' (ERDC/ITL SR-'+yr+'-'+no+')'
        elif stem.startswith('FC_'):
            title=re.sub(r'(?<=\d)_(?=\d)', '-',stem.split('_20')[0]).replace('_',' ')+' 2024 Change 1'
        elif stem.startswith('ERDC_'):
            title='ERDC/ITL '+stem.split('_',2)[2].split('_RECORD')[0].replace('_','-')+' Record Package Guidance'
        else:title='ER '+'-'.join(stem.split('_')[1:4])
        current.append(title+' ['+f.name+']')
    cad=cad[cad.rfind('Table 2-3. Sheet file discipline designators. ' ,0,cad.find('Table 2-3 (cont.)')):]
    with zipfile.ZipFile(next(p.glob('correspondence/*memo*.docx'))) as z:
        memo=' '.join(t.text or '' for t in ET.fromstring(z.read('word/document.xml')).iterfind('.//{*}t'))
    job=re.search(r'WORK ORDER (\d+)',memo)[1]
    fees=[int(n.replace(',','')) for n in re.findall(r'\$([\d,]+)',memo)][:2]
    register=finish_register(wb,p,memo,fees)
    rates={r[0]:r[2] for r in openpyxl.load_workbook(next(p.glob('correspondence/*rate*.xlsx')),data_only=True)['PRODUCTION RATES'].values}
    basis=dict(packages={},governing_standards=current,rejected_standards=rejected,void_markups=[],rate_parameters=dict(production_start=str(rates['Production start'])[:10],sheets_per_day=rates['Production throughput'],days_per_bundle=rates['Bundle processing']))
    items={f.name.replace('.schema.json','.csv'):[json.loads(f.read_text())['columns']] for f in p.glob('templates/*.schema.json')}
    notes=['FC 1-300-09N, 12-3.3.4 places owner directives above A/E/C CAD. For this amendment use A/E/C CAD Standard 4.2.1 and Appendix layers '+', '.join(layers)+'. FC 12-3.6.1 mandates Z-ANNO-REVC and Z-ANNO-REVS only for record drawings. The work is a solicitation change before award, so that exception does not apply.']
    continuation=[]
    for terms in records(p/'contract/solicitation_schedule.csv'):
        bp=terms['PACKAGE']
        index={r['SHEET_NUMBER']:r for r in records(next(p.glob('index/*'+bp+'.csv')))}
        marks,refs=read_plan(p/'drawings'/(bp.lower().replace('-','')+'_current'),index)
        log=ET.parse(next(p.glob('review/*'+bp+'.xml'))).getroot()
        rows=list(evaluate_log(p/'review',log,index,marks,refs,bool(terms['ADVERTISED_DATE'])))
        b,reject,bundles,finish,note=optimize(index,rows,terms,memo,rates,mode,cap,layers,fees,windows)
        basis['packages'][bp]=b
        notes.append(note)
        def join(s):return ';'.join(sorted(s))
        for r in rows:
            reason=r['reason']
            if reason:basis['void_markups'].append(dict(comment_id=r['id'],reason=reason))
            decline=r['id'] in reject
            yes=not reason and not decline
            answer=reason or ('Keep existing presentation at '+r['sn']+' because this preference does not justify additional issue costs.' if decline else r['action']+' Coordinate '+join(r['changed']|r['impacted'])+'.')
            items['disposition_register.csv'].append([bp,r['id'],r['who'],r['level'],'VOID' if reason else 'VALID',reason,'NOT_APPLICABLE' if reason else 'NON_CONCUR' if decline else 'CONCUR',answer,r['sn'],r['view'],r['kind'] if yes else 'NONE',join(r['changed']) if yes else '',join(r['impacted']) if yes else '','VOID' if reason else 'NON_CONCUR_DOCUMENTED' if decline else 'INCORPORATED'])
        number=b['change_number']
        mark=str(int(number)) if number else ''
        issued=set().union(*bundles)
        def order(s):
            disc=index[s]['DISCIPLINE_DESIGNATOR']
            front=re.search(r'GENERAL NOTES|ABBREVIATIONS|LEGEND',index[s]['SHEET_NAME'],re.I)
            return (cad.find(' '+disc+' '),0 if front else 1,s)
        classes={'ADD':[],'REPLACE':[]}
        for i,s in enumerate(sorted(index,key=order),1):
            d=index[s]
            action='UNCHANGED'
            if s in issued:
                action='ADD' if d.get('added') else 'REPLACE'
                classes[action].append(s+' ['+d.get('NAVFAC_DWG_NO',job+'-'+s.replace('-',''))+'] '+d['SHEET_NAME']+' - '+('ADDED' if action=='ADD' else 'REPLACED')+' SHEET')
                pos=d['history']+1
                if pos>8 and b['overflow_option']==1:pos=1
                items['revision_log.csv'].append([bp,s,mark,'COORDINATED DESIGN REVIEW CORRECTIONS' if number else 'NO REVISION ENTRY',finish.strftime('%b %Y').upper() if number else '',pos if number else '',b['overflow_option']])
            items['sheet_index.csv'].append([bp,i,s,d['SHEET_NAME'],(mark if s in issued else '') or d['CURRENT_REVISION'],action,'YES' if s in issued else 'NO'])
        stem=job+('Amend'+number if number else '')
        for k,group in enumerate(bundles,1):
            for j,s in enumerate(sorted(group,key=order),1):
                items['issue_plan.csv'].append([bp,k,stem+f'dwg{k:02}.pdf',s,index[s]['DISCIPLINE_DESIGNATOR'],index[s]['PLOT_PDF_MB'],j])
        if number:
            idx=next((s for s in issued if index[s]['SHEET_NAME'].strip().upper()=='DRAWING INDEX'),None)
            continuation.extend(['# CONTINUATION SHEET '+bp+' AMENDMENT '+number,terms['SOLICITATION_NO']+' '+stem+'.pdf','DRAWINGS','00 01 15 LIST OF DRAWINGS and DRAWING INDEX'])
            if idx:continuation.append('On NAVFAC Drawing No. '+index[idx]['NAVFAC_DWG_NO']+' ('+idx+') update the drawing index by discipline as listed below.')
            for action,strings in classes.items():continuation.extend([action,*strings])
        else:continuation.append(bp+' incorporated before advertisement. No solicitation amendment or continuation sheet.')
    items.update({'constraint_register.xlsx':register,'continuation_sheet.md':'\n\n'.join(continuation),'design_basis.md':'```json\n'+json.dumps(basis,indent=2)+'\n```\n'+'\n\n'.join(notes)})
    write_package(dest,items,set(re.findall(r'`([a-z_]+\.(?:md|xlsx|csv))`',source.read_text())) - {source.name})
    print(json.dumps({k:len(v)-1 for k,v in items.items() if k.endswith('.csv')}))
