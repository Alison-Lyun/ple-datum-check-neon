# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Build a linked project manual and design tables from the contract inventory."""
def clauses(text):
    text=re.sub(r'\n\nIES-.*?\n[^\n]*Page \d+\n',' ',text)
    return {k:squash(v) for k,v in re.findall(r'(?ms)^(\d+\.\d+(?:\.\d+)?) (.*?)(?=^\d+[. ]|\Z)',text)}
class Project:
    def __init__(self,base,source):
        self.base=base
        self.buses={}
        log=table(base,'*Transmittal*.xlsx')
        for mask in ('OPR*docx','*One-Line*Rev*.dxf','UP*Rev*.pdf'):
            file=single(base,mask)
            code=file.stem.split('_')[0]
            revision=next(rev for doc,rev,date,status in log if str(doc).startswith(code+' ') and str(status).startswith('current'))
            assert revision.replace(' ','').lower() in file.stem.lower(),code
        self.std=extract(base,'IES-*_Installation*.pdf')
        self.owner=extract(base,'OPR*Rev*.docx')
        self.sow=extract(base,'SOW*.docx')
        self.data=collections.defaultdict(list)
        self.headers={k:re.findall(chr(96)+r'(\w+)'+chr(96),v) for k,v in re.findall(r'(?m)^\|\s*'+chr(96)+r'(\w+)'+chr(96)+r'\s*\|([^|]+)',source.read_text())}
        for name,extra in [('Feeders',['design_load_a','max_vd_pct','ampacity_a']),('Photometric',['target_fc','max_ratio','floor_area_ft2']),('StepLoad',['running_before_kva'])]:
            self.headers[name].extend(extra)
        order=Document(single(base,'SOW*.docx'))
        self.codes=[];self.manual={}
        for tab in order.tables:
            for row in tab.rows:
                cells=[squash(c.text) for c in row.cells]
                if len(cells)==3 and cells[1]=='G':self.codes.append((cells[0].split(' (')[0].lower(),cells[2]))
                if re.fullmatch(r'\d\d \d\d \d\d.*',cells[0]):self.manual[cells[0]]=cells[1]
        self.spec=clauses(self.sow);self.rule=clauses(self.std);self.opr=clauses(self.owner)
        required=next(s for s in self.spec.values() if 'only deliver' in s)
        pattern=r'(\d\d \d\d \d\d) ([A-Z][A-Z0-9 /(),-]+)(?=[;.])'
        self.scope=dict(re.findall(pattern,required.split('only deliver')[1].split('. ')[0]+'.'))
        self.manual.update(re.findall(pattern,required))
        assert self.scope and self.codes
    def find(self,*rec):
        dest=self.data['Findings']
        dest.append([f'F{len(dest)+1:03}',*rec])
    def register(self,doc,num,what,val,scope=None):
        dest=self.data['Register']
        dest.append([f'R{len(dest)+1:03}',doc,num,what,str(val),scope or ', '.join(self.scope)])
    def policy(self,title):
        s=self.rule;o=self.opr
        which=lambda *ks:[s[k] for k in ks]
        ratings=self.data['ShortCircuit']
        lines=['Apply the following project requirements in place of conflicting general provisions.',self.spec['3.7'].split('. ',1)[-1],s['9.1']]
        if 'STUDIES' in title:
            lines+=[self.spec['3.5'].split('. ',1)[-1],s['9.2'],'Calculate bolted fault current, time-current coordination and arc flash incident energy with working distances and boundaries. Verify field settings and install permanent equipment labels.']
        else:
            lines+=['Delegate seismic restraint design to a registered professional engineer for Designer of Record review. '+s['7.2']]
            letter=extract(self.base,'UP*Rev*.pdf')
            mva,xr,kva,volt,z,txr=floats(r'([\d.]+) MVA, X/R = ([\d.]+).*?(\d+) kVA, (\d+)Y.*?Z = ([\d.]+) %, X/R = ([\d.]+)',letter)
            lines.extend([
                f'Use the current utility service letter. Primary available three-phase fault capacity is {mva:g} MVA at X/R = {xr:g}. Model the utility transformer at {kva:g} kVA, {volt:g} V secondary, {z:g} percent impedance and X/R = {txr:g}. Start the contract study at its secondary terminals. Confirm source data before final analysis.',
                'The Contractor shall submit manufacturer time-current curves and transformer inrush and damage curves with equipment submittals. Show all upstream protective devices on composite log-log plots. Include cable damage, fuse minimum melt and total clearing, and maximum short-circuit current. Demonstrate selective coordination on both sources. Identify conflicts and show that feeder restoration will not cause nuisance trips.',
                'Submit a protective device settings table identifying the device and load, breaker sensor rating, long-time, short-time and instantaneous pickup, time delays, ground-fault pickup and delay, and applicable relay ratios and fuse ratings. The Designer of Record shall review proposed changes. Adjust conductor sizes at the direction of the Designer of Record if trip settings change.',
                'For each main breaker report separate line-side and bus-side incident energy at 18 inches, arc flash boundary and required PPE. Analyze normal utility, emergency generator and maintenance modes. Label for the worst case. Credit a new upstream breaker only after NETA ATS commissioning verifies trip-unit operation. Calculate with actual trip settings. Mark the conductor ampacity limit on adjustable devices and warn that changing settings can change arc flash energy.',
                'Provide permanent arc flash labels with equipment identification, nominal voltage, incident energy, working distance, arc flash boundary and study date. Submit signed and sealed final reports and native editable SKM PowerTools files to the Designer of Record for review before energization.'
            ])
        if 'DISTRIBUTION' in title:
            lines+=which('4.1','4.3','4.4','4.5','5.1','5.2','5.4','6.1')
            lines+=[o['5.3'],o['5.4'],'Provide fully rated equipment without series combinations. Follow the coordinated feeder schedule for conductor quantities and raceway trade sizes.']
            lines+=[f'{u} V panelboards: minimum short-circuit current rating {max(k for b,v,a,k in ratings if v==u and not b.startswith(("ATS","MSB")))} kA symmetrical.' for u in sorted({x[1] for x in ratings})]
        if 'SWITCHBOARD' in title:
            lines+=[o['5.2'],s['8.1'],s['5.2'],s['5.4']]
            for bus,v,a,k in ratings:
                if bus.startswith('MSB'):lines.append(f'{bus}: {v} V. Minimum short-circuit current rating {k} kA symmetrical. Provide an electronic-trip main breaker with ground-fault protection. Use fully rated devices.')
        if 'ENGINE-GENERATOR' in title:
            kw,kva,dip,t=self.gen
            hours=max(floats(r'(\d+) hours at full load',text)[0] for text in [s['10.2'],o['5.5']])
            lines+=[f'Provide a single standby engine-generator rated {kw:g} kW, {kva:g} kVA. NFPA 110 Class {hours:g}, Type 10, Level 1. Provide {hours:g} hours at full load in a UL 142 double-wall sub-base tank with leak detection.']
            machine=extract(self.base,'GEN-1*pdf')
            connection=re.search(r'(\d+Y/\d+ V, [^\n]+)',machine)
            speed=re.search(r'([0-9]+ Hz, [0-9]+ rpm, [0-9]+ pole)',machine)
            if connection and speed:
                lines.append(f'Provide one standby diesel generator set rated {kw:g} kW at {kw/kva:g} power factor lagging, {kva:g} kVA. Output shall be {connection[1]}, {speed[1]}.')
            lines.append(f'Use ultra-low-sulfur No. 2 diesel fuel. Provide one UL 142 listed double-wall sub-base tank sized for {hours:g} hours at full load with integral leak detection. Meet NFPA 110, Type 10, Level 1, Class {hours:g}.')
            lines+=[s['10.1'].split(';')[0],o['5.5']]+which('10.3','10.4','10.5')
            lines+=[s['10.7'].split('These limits')[0], 'Demonstrate the following load sequence during acceptance testing.']
            for i,group,start,pct,delay,_ in self.data['StepLoad']:lines.append(f'Step {i} — {group}. Starting load {start:.1f} kVA. Calculated dip {pct:.2f} percent and recovery {delay:.2f} seconds.')
        if 'TRANSFER' in title:
            lines+=[s['10.6'],o['5.5'].split('; ')[2]+'.','Restore emergency loads within 10 seconds. Use independent life safety and optional standby transfer paths.']
            lines+=[f'{b} minimum withstand and closing rating {k} kA symmetrical at {v} V.' for b,v,a,k in ratings if b.startswith('ATS')]
        if 'LIGHTING' in title:
            lines+=[o['5.6'],s['11.2'].split(', exterior')[0]+' minimum. Provide 0-10 V dimming.',s['11.3'],s['11.5'],f'Use the Designer of Record lighting layout and quantities in the Photometric schedule. Calculated overall lighting power density is {self.lpd:.5f} W/ft². Verify maintained illumination in the field.']
        for name in ['switchboard','engine-generator set','transfer switch','lighting controls','surge protective devices','LED luminaires']:
            if name.split()[0].upper() not in title and not (name.startswith('LED') and 'LIGHTING' in title or name.startswith('surge') and 'DISTRIBUTION' in title):continue
            for key,desc in [('6.2','Warranty'),('6.3','Training')]:
                v=re.search(r'\b'+name+r' (\d+ (?:years|hours))',o[key],re.I)
                if v:lines.append(f'{desc} for {name}: {v[1]}.')
        if 'SWITCHBOARD' in title or 'TRANSFER SWITCH' in title:
            for tag,(volt,ph,wires,amp) in self.buses.items():
                if tag.startswith('ATS' if 'TRANSFER' in title else 'MSB'):
                    lines.append(f'{tag}: {volt} V, {ph} phase, {wires} wire, {amp} A bus.')
        if 'STUDIES' in title:
            lines+=['Use IEEE 3002.3 for short-circuit analysis. Perform a protective device time-current coordination study and arc flash analysis per NFPA 70E, IEEE 1584 and IEEE 1584.1. Use as-built data including utility and standby operating modes. Submit an editable native SKM PowerTools model and seal the studies. Provide equipment labels and final trip settings before energization.']
        if 'DISTRIBUTION' in title:
            lines+=[s['8.1'],s['11.3'],'Provide XHHW-2 copper feeders and THHN/THWN-2 copper branch circuit conductors. Provide separate equipment ground and insulated neutral buses. Provide single-section wall-mounted dead-front panelboards with a maximum of 54 poles. Use dedicated feeders and bolt-on circuit breakers. Balance phase loads within 5 percent.',
            'Provide a dedicated distribution leg for fire alarm and mass notification systems in accordance with NFPA 72 and NFPA 70 Article 760. Install lock-on circuit breakers marked red on all fire protection feeders and branch circuits downstream of the service disconnect. Provide white-on-red laminated plastic labels reading “Fire Protection/Life safety Equipment.”',
            'Provide Type 1 or Type 2 external surge protective devices listed to UL 1449. Provide a surge counter, Form C dry contacts and leads not exceeding 3 feet. At the service entrance provide 40 kA per mode L-N, L-G and N-G and 80 kA L-L. At the cascaded branch panelboard provide 20 kA per mode L-N, L-G and N-G and 40 kA L-L.',
            'For 480Y/277 V service, maximum voltage protection ratings are 1200 V L-N, L-G, N-G and 2000 V L-L. For 208Y/120 V branch protection, maximum values are 700 V L-N, L-G, N-G and 1200 V L-L. Meet more stringent lightning protection ratings where applicable.']
            for v in sorted({r[1] for r in ratings}):
                level=max(k for b,u,a,k in ratings if v==u and not b.startswith(('MSB','ATS')))
                lines.append(f'Provide {v} V panelboards with a minimum interrupting rating of {level*1000:,} amperes RMS symmetrical. Series ratings are not permitted.')
        if 'SWITCHBOARD' in title:lines+=['Provide a front accessible UL 891 switchboard meeting NEMA PB 2 with vertical steel barriers isolating each section. Provide a hinged front.']
        if 'ENGINE-GENERATOR' in title:
            lines+=[f'Delay optional standby transfer by {self.lag:g} seconds after the emergency transfer. Allow recovery to steady state between steps.',s['6.1']]
        if 'LIGHTING' in title:
            t,=floats(r'interior (\d+) K',o['5.6'])
            cri,=floats(r'CRI (\d+)',s['11.1'])
            lines.append(f'Provide interior LED luminaires with correlated color temperature {t:g} K and minimum color rendering index (CRI) {cri:g}.')
            for style,value in re.findall(r'(troffers|linear ambient|downlights) (\d+) lm/W',s['11.2']):
                lines.append(f'For {style}, provide minimum luminaire efficacy of {value} lumens per watt ({value} lm/W), including driver losses.')
            lines+=['Provide stand-alone room lighting controls. Provide occupancy sensing, automatic shutoff and continuous 0-10 V dimming to 10 percent. Supply egress lighting and exit signs from the emergency generator life safety branch.']
        return '\n'.join(self.cross(t) for t in lines)
    def cross(self,t):
        def title(m):
            num=m[1]
            return 'Section '+num+' '+self.manual[num] if num in self.manual else m[0]
        for k,name in self.manual.items():
            t=re.sub(r'(?i)\bSection +'+re.escape(k)+r' +'+re.escape(name),lambda m:'Section '+k,t)
        return re.sub(r'(?i)\bSection +(\d\d \d\d \d\d(?:\.\d\d(?: \d\d)?)?)',title,t)
    def workbook(self):
        from openpyxl.styles import Font,PatternFill,Alignment
        from openpyxl.utils import get_column_letter
        book=openpyxl.Workbook();book.remove(book.active)
        for name,fields in self.headers.items():
            sheet=book.create_sheet(name);sheet.append(fields)
            for row in self.data[name]:
                assert len(row)==len(fields),(name,len(row),fields)
                sheet.append(row)
            sheet.freeze_panes='B2';sheet.auto_filter.ref=sheet.dimensions
            for col in sheet.columns:
                width=min(58,max(14,max(len(str(c.value)) for c in col)+2))
                sheet.column_dimensions[col[0].column_letter].width=width
                for cell in col:
                    cell.alignment=Alignment(wrap_text=True,vertical='center')
                    cell.font=Font(name='Calibri',size=10,bold=cell.row==1,color='FFFFFF' if cell.row==1 else '163854')
                    cell.fill=PatternFill('solid',fgColor='164E63' if cell.row==1 else 'E6F3F4' if cell.row%2 else 'FFFFFF')
                    if isinstance(cell.value,float):cell.number_format='0.0000'
            for i in range(1,sheet.max_row+1):
                sheet.row_dimensions[i].height=30 if i==1 else max(22,16*max(math.ceil(len(str(x.value))/(sheet.column_dimensions[x.column_letter].width*.84)) for x in sheet[i]))
        data=io.BytesIO();book.save(data);return data.getvalue()
def specification_package(base,dest,mode,source):
    out=Project(base,source)
    rooms,lights,runs=coordination(base)
    circuits(base,out,runs,steps(base,out))
    illumination(base,out,rooms,lights)
    for glob,group in [('SOW*docx',out.spec),('OPR*Rev*.docx',out.opr),('IES-*_Installation*.pdf',out.rule)]:
        for n,v in group.items():
            if not v or 'revision history' in v.lower():continue
            out.register(single(base,glob).stem,n,v[:110],v[:310])
    for doc,ref,summary,value in [
        ('UFC 3-520-01 Change 1','3-2.11','Minimum interrupting ratings','14 kA 480 V, 10 kA 208 V'),
        ('UFC 3-501-01','3-2.7.1','Maximum voltage drop','3 percent feeder, 5 percent total'),
        ('FDB-01 Rev 1','3-6','Power factor and fill','0.90 lagging, 40 percent'),
        ('PCB-01 Rev 1','4-8','Grid and light loss factor','1 ft, 0.81'),
        ('GSB-01 Rev 1','3-5','Step response',str(out.gen)),
        ('IES-26 Rev 4','11.7','Whole-building interior LPD, W/ft2',round(out.lpd,6)),
        ('SCB-01 Rev 1','2-4','Three-phase fault current','4 x motor FLA at 480 V'),
        ('FAR 11.002','(a)(1)(ii)','Minimum needs','Performance requirements')]:
        out.register(doc,ref,summary,value)
    for bus,v,a,k in out.data['ShortCircuit']:out.register('SCB-01 Rev 1','3',bus+' minimum rating',str(k)+' kA')
    for mask,keys in [
        ('UFC_3-501*pdf',['3-2.4','3-2.5','3-2.6','2-1.10','3-2.7.1']),
        ('UFC_3-520*pdf',['3-2.4','3-2.5.1','3-2.5.2','3-2.7','3-2.11','3-2.12','3-4.1.1','3-4.1.2','3-6.2.2','3-12'])]:
        body=extract(base,mask)
        doc=single(base,mask).stem.split('_')
        for clause in keys:
            hits=re.findall(r'(?m)^'+re.escape(clause)+r' *\n(?![^\n]*\.\.\.)([^\n]+)\n((?:[^\n]+\n){1,4})',body)
            if hits:
                head,value=hits[-1]
                out.register('UFC '+doc[1]+(' Change 1' if '_C1' in mask or 'C1' in doc[-1] else ''),clause,head,squash(value)[:235])
    for g,refs in [('SOW*docx',out.spec),('OPR*docx',out.opr),('IES-*_Installation*.pdf',out.rule)]:
        ident=squash(single(base,g).stem.replace('_',' ').replace('Rev','Rev '))
        for ref,v in refs.items():
            if ref=='3.9' or ref=='11.6':continue
            for sentence in re.split(r'(?<=[.;]) (?=[A-Za-z])',v)[1:]:
                if len(sentence)>20:out.register(ident,ref,sentence[:100],sentence[:250])
    for mask,ref,detail in [('GSB*pdf','3','Transient voltage dip'),('GSB*pdf','4','Voltage recovery'),('GSB*pdf','5','Step sequence'),('GEN*pdf','Alternator','Standby kVA'),('IES-*_Installation*.pdf','10.7','Maximum voltage dip and recovery'),('IES-*_Installation*.pdf','10.6','Delayed optional standby transfer')]:
        out.register(single(base,mask).stem.split('_')[0],ref,detail,{'3':'100 Xd2 S / (base + Xd2 (S + running))','4':'0.6 + 0.08 times dip','5':'Emergency first, all loads exactly once','Alternator':out.gen[1],'10.7':f'{out.gen[2]:g} percent, {out.gen[3]:g} seconds','10.6':f'{out.lag:g} seconds'}[ref])
    out.find(single(base,'GSB*pdf').stem,'5 b','Optional standby loads cannot transfer with life safety loads under IES-26 10.6',f'Delay optional standby transfer by {out.lag:g} seconds.')
    source_ledger(out,base)
    items={}
    for number,scope in out.scope.items():
        tree=ET.parse(single(base,number+'.SEC')).getroot()
        title=squash(fragment(tree.find('STL')))
        out.data['Sections'].append([number,title,'Scope of work 3.9 — '+scope])
        items['specs/'+number+'.docx']=master_doc(tree,number,out,out.policy(title))
    items['design_basis.xlsx']=out.workbook()
    write_package(dest,items,set(items))
    print(json.dumps({k:len(v) for k,v in out.data.items()}))
