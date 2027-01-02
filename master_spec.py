# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Tailor English SpecsIntact master clauses and render explicit paragraph structure."""
from docx import Document
from docx.shared import Pt, Inches
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import xml.etree.ElementTree as ET
def squash(s):return ' '.join(s.split())
def fragment(n):
    if n.tag in ('NTE','MET','NPR','AST','TAB','DEL'):return ''
    if n.tag=='TAI' and 'ARMY' not in n.get('OPT',''):return ''
    return (n.text or '')+''.join(fragment(c)+(c.tail or '') for c in n)
def tailor(s,policy):
    s=squash(s)
    def preferred(v):
        text=v.strip().lower()
        if text in ('no','yes','a','an','the'):return False
        if len(text)<2:return False
        return bool(re.search(r'(?<!\w)'+re.escape(text)+r'(?!\w)',policy,re.I))

    def pick(m):
        variants=[v.strip() for v in re.findall(r'\[([^\[\]]*)\]',m[0]) if v.strip() and '__' not in v]
        if not variants:return ''
        valid=[v for v in variants if not re.search(r'(?i)\b(?:navy|air force|biodiesel|design-build)\b',v)]
        for v in valid:
            if preferred(v):return v
        return next(iter(valid),'')
    for _ in range(8):
        if '[' not in s:break
        s=re.sub(r'\[[^][]*\](?:\s*\[[^][]*\])*',lambda m:' '+pick(m)+' ',s)
    s=re.sub(r'\s+([.,;:)])',r'\1',s)
    if re.search(r'[\[\]]|__|[{}]|(?:^| )NOTE:|UFGS-|(?i:specify here|select one|tailor this|insert (?:the )?applicable|as follows: *$)',s):return ''
    s=re.sub(r'\s+([.,;:)])',r'\1',s)
    return squash(s)
def master_doc(tree,number,out,policy):
    doc=Document()
    n=doc.styles['Normal']
    n.font.name='Arial';n.font.size=Pt(10)
    n.paragraph_format.space_after=Pt(5)
    sect=doc.sections[0];sect.top_margin=sect.bottom_margin=Inches(.85)
    sect.header.paragraphs[0].text='DESIGN SIMULATION     /     '+number+'     /     NOT FOR CONSTRUCTION'
    foot=sect.footer.paragraphs[0]
    foot.text=number+'     /     '
    page=OxmlElement('w:fldSimple');page.set(qn('w:instr'),'PAGE');foot._p.append(page)
    doc.core_properties.author='Datum Check'
    title=squash(fragment(tree.find('STL')))
    doc.core_properties.title=title
    doc.add_heading('SECTION '+number,0);doc.add_heading(title,1)
    doc.add_paragraph(squash(fragment(tree.find('DTE'))))
    generator_lighting='LIGHTING' in title and 'generator life-safety branch' in out.opr['5.6']
    base_tank='ENGINE-GENERATOR' in title and 'sub-base tank' in out.opr['5.5']
    # Apply exclusions only inside a named inventory, never to a general
    # reference to a related system. Keep material restrictions such as RoHS.
    inventory=re.search(r'(?i)Not in this project:\s*([^.]+)',squash(out.sow))
    excluded=inventory[1].lower() if inventory else ''
    def outside(t):
        for key,pattern in [('fire pump',r'fire pumps?'),('medium-voltage',r'medium[- ]voltage cable'),
                 ('relay panels',r'lighting relay panels?'),('ups (owner-furnished',r'(?<!-)(?-i:UPS)|uninterruptible power suppl(?:y|ies)'),
                 ('hazardous (classified)',r'hazardous (?:\(classified\) )?areas?')]:
            if key in excluded and re.search(r'(?i)\b(?:'+pattern+r')\b',t):return True
        return False
    def trim_inventory(t):
        if 'fire pump' in excluded:
            t=re.sub(r'(?i),? except (?:provide )?fire pump (?:motors|controllers) as specified in Section 21 30 00 FIRE PUMPS\.', '.',t)
            t=re.sub(r'(?i)(?: and in fire pump rooms|, fire pump rooms,)',lambda m:',' if m[0].endswith(',') else '',t)
        if 'hazardous (classified)' in excluded:
            t=t.replace(' in non-hazardous areas','')
        return '' if outside(t) else t
    def omit(t):
        if generator_lighting and re.search(r'(?i)\b(?:mini inverters?|self-powered|emergency drivers?|batter(?:y|ies)|central emergency lighting|emergency lighting units?|emergency ballasts?|ELUs?|unit equipment)\b',t):return True
        if base_tank and re.search(r'(?i)\b(?:day tanks?|auxiliary fuel pump|fuel transfer pumps?|bulk fuel storage|remote fuel tank|paralleling|synchroniz(?:ation|ing|er)|load sharing)\b',t):return True
        return re.search(r'(?i)\b(?:medical facilities|healthcare facilities|naval|navy|air force|motor control centers?|busway|cable trays?|hazardous locations|residential|photovoltaic|400 hz|270 v dc|load centers?|paralleling switchgear|natural gas|biodiesel|lighting control panels?|medium voltage|wireless lighting|networked lighting|photometric plans?|photometric calculations|sample luminaires|marine corps|design-build|salt spray)\b',t)
    def resolve(node):
        # Resolve technical clauses against the active owner and bus records.
        temp,=floats(r'interior (\d+) K',out.opr['5.6'])
        ground,=floats(r'(\d+) ohms',out.rule['6.1'])
        years,=floats(r'LED luminaires (\d+)',out.opr['6.2'])
        raw=fragment(node)
        if not raw:return ""
        if 'STUDIES' in title:
            if raw.startswith('The scope of the studies must begin'):
                return out.spec['3.5'].split('. ',1)[1]+' '+out.service
            if raw.startswith('Perform the arc flash hazard study'):
                return ('Perform the arc flash hazard study per IEEE 1584, IEEE 1584.1 and NFPA 70E. Evaluate Line Side and Bus Side at main breakers for normal, generator and applicable maintenance settings. Use a working distance of 18 inches (1.5 ft). Report incident energy, arc flash boundary and governing mode for each location. Target 8 cal/cm2 or less. Recommend mitigation and explain any unmet target. Record adjustable software parameters, protective settings and coordination impacts.')
            if raw.startswith('Document and'):return 'Identify and justify assumptions for unavailable protective device, equipment and system data.'
        if re.search(r'(?i)^(?:Single rod electrode|Multiple rod electrodes|Ground mat) -',raw):
            return out.rule['6.1'] if raw.startswith('Single') else ''
        if any(squash(fragment(c)) not in out.manual for c in node.iter('SRF')):return ''
        txt=trim_inventory(tailor(raw,policy))
        if omit(txt) or re.search(r'(?i)G,\s*;|[\s(]G,\s*$|[ ]{1}(?:kVA|kW|ohms|hours|percent|feet|volts) (?:maximum|minimum) without',txt):return ''
        if re.search(r'(?i)(?:^|\s)(?:prime engine|load sharing|parallel operation|bypass closed transition|class G1|MIL-DTL-16884|JP-5|generator sets in parallel|service entrance rated\.|rigid aluminum conduit|bus tap|residential|medical facility|rating: (?:amperes|volts))',txt):return ''
        if re.search(r'(?i)(?:\b(?:for|of|a|at|within|be|to|the|and|or)\s*[.,]$|:\s*(?:amps|volts|hours|percent|seconds|kW|amperes)\b|(?:at|of|than|for|within|exceed|be|a|to)\s+(?:volts|kVA|kW|hours|amperes|percent|seconds|ohms)\b)',txt):return ''
        txt=re.sub(r'\b(?:[2-6]\d00)\s*(?:Kelvin|K)\b',f'{temp:g} K',txt)
        if 'LIGHTING' in title:txt=re.sub(r'five year minimum replacement warranty',f'{years:g} year minimum replacement warranty',txt)
        if 'TRANSFER' in title:txt=txt.replace('Number of Phases: One','Number of Phases: Three')
        if 'ground' in txt.lower() and 'resistance' in txt.lower():txt=re.sub(r'\b(?:5|25) ohms\b',f'{ground:g} ohms',txt)
        if 'ENGINE-GENERATOR' in title:
            txt=re.sub(r'Class\s*G[1-4]\b','Class '+re.search(r'class (G\d)',out.rule['10.7'])[1],txt)
            if txt.startswith('The engine-generator set governor and voltage regulator'):return out.rule['10.7'].split('These limits')[0]
        if re.search(r'\bUFC\s|:\.|load sharing|parallel operation|JP-5|prime power',txt,re.I):return ''
        if 'System Analyzer' in txt:
            years,=floats(r'(\d+) years of power system study experience',out.spec['3.5'])
            txt=re.sub(r'\d+ years of experience',f'{years:g} years of experience',txt)
        txt=re.sub(r'\bUFM 3-560-01NFPA','NFPA',txt)
        txt=re.sub(r'AUTOMATIC TRANSFER SWITCH(?:ES)? AND BY-PASS/ISOLATION SWITCH','AUTOMATIC TRANSFER SWITCHES',txt)
        if 'LIGHTING' in title:
            if 'Minimum Color Rendering Index' in txt and 'no color-critical' in out.opr['5.6']:
                cri,=floats(r'CRI (\d+)',out.rule['11.1'])
                return f'Minimum Color Rendering Index (CRI) of {cri:g}.'
            txt=txt.replace('CEC Title 20. ','')
        if 'STUDIES' in title and 'new construction' in out.spec['1.1']:
            if txt.startswith('The "source bus"'):return 'Model the transformer secondary and the standby generator as distinct sources in the respective transfer-switch positions.'
            if txt.startswith('Where the available fault current'):return 'Confirm maximum and minimum utility contributions with the utility and document the source of each value.'
            txt=txt.replace('new or modified equipment','new equipment').replace('installation/modification','installation')
            if txt.startswith('The naming of existing'):return 'Coordinate unique identifiers for all components with the Government and the single line diagram.'
            if txt.startswith('The System Verifier may'):txt=txt.split('The System Verifier may communicate')[0].strip()
            if txt.startswith('Include descriptive and technical data for existing'):return 'Provide manufacturer data, nameplate ratings and adjustable features for all proposed protective devices.'
            if txt.startswith('Document and.'):return 'Document and justify assumptions for unavailable protective device, equipment and system data.'
            if 'Load Flow Study' in txt:return ''
            txt=txt.replace('existing and recommended ratings and settings','as-installed and recommended ratings and settings')
            txt=txt.replace('existing and new','installed').replace('existing equipment','installed equipment').replace('each existing','each installed')
            txt=txt.replace('Use the results of the load flow study to perform','Use verified operating conditions to perform').replace('load flow study and fault current study','fault current study')
        return re.sub(r'(AUTOMATIC TRANSFER SWITCHES)\s*\1',r'\1',out.cross(txt))
    def walk(node,idx,depth=0):
        counter=0;item=0;body=[]
        for c in node:
            if c.tag=='SPT':
                ttl=resolve(c.find('TTL')) if c.find('TTL') is not None else ''
                if not ttl or omit(ttl):continue
                if generator_lighting and ttl=='Self-Diagnostic Circuitry for LED Drivers':continue
                if outside(ttl):continue
                if 'STUDIES' in title and ttl.lower()=='load flow study':continue
                if re.search(r'(?i)\b(?:prime rated sets|capacity, prime|synchronizing panel|automatic paralleling|400 hertz|metal-clad cable|armored cable|liquid-tight flexible nonmetallic conduit|flat conductor cable|nonmetallic sheathed cable|lighting control panelboards|centralized control systems|led emergency drivers|meter base only|restrictions applicable to aluminum conduit)\b',ttl):continue
                sub=idx+'.'+str(counter+1)
                more=walk(c,sub,depth+1)
                context={'PANELBOARDS':['5.1'],'CONDUIT AND FITTINGS':['4.5'],'WIRES AND CABLES':['4.1','4.3','4.4'],'SURGE PROTECTIVE DEVICES':['5.2'],'METERING':['8.1'],'LIGHTING CONTROLS':['11.3'],'LED LIGHT SOURCES':[]}
                more=[(0,out.rule[key]) for key in context.get(ttl.upper(),[])]+more
                if 'DISTRIBUTION' in title:
                    if ttl.upper()=='GROUNDING AND BONDING':
                        ring=squash(re.search(r'(?is)12\.2\s+.*?ground ring(.*?grounding electrode system\.)',out.std)[1])
                        more[:0]=[(0,'Provide a copper ground ring '+ring),(0,out.rule['6.1'])]
                    if ttl.upper()=='PANELBOARDS':
                        for row in policy.splitlines():
                            rating=re.match(r'(\d+) V panelboards: minimum short-circuit current rating ([0-9.]+) kA',row)
                            if rating:
                                amps=round(float(rating[2])*1000)
                                more.insert(0,(0,f'Provide {rating[1]} V panelboards with a minimum short-circuit current rating (SCCR) of {amps} amperes rms symmetrical. Provide fully rated breakers. Series ratings are prohibited.'))
                if 'ENGINE-GENERATOR' in title and ttl.upper()=='SITE CONDITIONS':
                    more=[(0,out.rule['1.4']),(0,'Verify site elevation, wet-bulb temperature and wind exposure before selecting equipment. Document site derating in the capacity calculations.')]
                if ttl.upper()=='LED LIGHT SOURCES':
                    more.insert(0,(0,out.rule['11.2'].split(', exterior')[0]+' minimum.'))
                if 'ENGINE-GENERATOR' in title:
                    kw,kva,dip,seconds=out.gen
                    hours=max(floats(r'(\d+) hours at full load',v)[0] for v in (out.rule['10.2'],out.opr['5.5']))
                    if ttl.upper()=='POWER RATINGS':
                        more.insert(0,(0,f'Provide standby rating {kw:g} kW at {kw/kva:g} power factor ({kva:g} kVA). Limit transient voltage dip to {dip:g} percent and recovery time to {seconds:g} seconds at each step.'))
                    if ttl.upper()=='CAPACITY, STANDBY':
                        more=[(0,f'Provide fuel capacity for {hours:g} hours at rated full load. Provide a UL 142 double-wall sub-base tank with leak detection.')]
                if base_tank and ttl.lower()=='integral main fuel storage tank':
                    duration=max(floats(r'(\d+) hours at full load',text)[0] for text in [out.rule['10.2'],out.opr['5.5']])
                    more.insert(0,(0,f'Furnish one integral UL 142 double-wall sub-base fuel tank. Provide usable capacity for {duration:g} hours at full load. Provide leak detection in the interstitial space with remote alarm. Submit capacity calculations using full-load fuel consumption, excluding unusable volume.'))
                if generator_lighting and 'EXIT AND EMERGENCY' in ttl.upper():
                    minutes,=floats(r'(\d+) minutes',out.rule['11.5'])
                    more.insert(0,(0,f'Supply exit signs and emergency egress luminaires from the generator life-safety branch through the Article 700 transfer switch. Provide UL 924 listed equipment. Restore lighting within 10 seconds and maintain emergency illumination for at least {minutes:g} minutes. Test transfer, duration and automatic return under loss of normal power.'))
                if more:
                    counter+=1
                    body.append((min(4,2+depth),sub+' '+(ttl.upper() if not depth else ttl)))
                    body.extend(more)
            elif c.tag=='REF':
                for k in c:
                    if k.tag=='RID':ref=squash(fragment(k))
                    elif k.tag=='RTL':
                        text=tailor(fragment(k),policy)
                        if text:body.append((0,ref+' '+text))
            elif c.tag=='TAI' and 'ARMY' in c.get('OPT',''):
                body.extend(walk(c,idx,depth))
            elif c.tag in ('OLG','ULG'):
                for j,row in enumerate(c.findall('OLI')):
                    line=resolve(row)
                    if line:body.append((0,(chr(97+j)+'. ' if j<26 else str(j+1)+'. ')+line))
            elif c.tag in ('TXT','ITM','LST','SUB','TST','PAR'):
                if c.tag=='ITM' and c.find('SUB') is not None:
                    label=resolve(c.find('SUB'))
                    if not label:continue
                    if any((k.text or '').strip()=='G' for k in c.findall('SUB')):
                        role=next((v for k,v in out.codes if k in label.lower()),out.codes[-1][1])
                        if 'STUDIES' in title and re.search(r'(?i)study|models?|coordination|fault|arc flash',label):role=out.codes[0][1]
                        label+='; G, '+role
                    body.append((0,label));continue
                line=resolve(c)
                if not line or len(line)<3:continue
                if c.tag=='ITM':
                    item+=1;line=str(item)+'. '+line
                body.append((0,line))
        return body
    parts=[walk(part,str(i)) for i,part in enumerate(tree.findall('PRT'),1)]
    for i,part in enumerate(tree.findall('PRT'),1):
        doc.add_heading(['','PART 1   GENERAL','PART 2   PRODUCTS','PART 3   EXECUTION'][i],1)
        blocks=parts[i-1]
        if not blocks:doc.add_paragraph('Not used.')
        if i==1:
            cited=' '.join(fragment(n) for n in tree.iter('TXT'))+' '+policy
            if 'STUDIES' in title:cited=' '.join(t for level,t in blocks if not re.match(r'^(IEEE|NFPA|NETA|UFM) .*?\(',t))+' '+policy
            candidates=[squash(fragment(n)) for n in tree.findall('.//REF/RID')]
            if 'STUDIES' not in title:
                cited=' '.join(t for rows in parts for level,t in rows if not any(t.startswith(c+' ') for c in candidates))+' '+policy
            blocks=[(level,text) for level,text in blocks if not (re.search(r'\bUFC\s',text) or any(text.startswith(name+' ') and not re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',cited) for name in candidates))]
        for level,text in blocks:
            if level:doc.add_heading(text,level)
            else:doc.add_paragraph(text)
        if i==1:
            pos=1+sum(level==2 for level,_ in blocks)
            doc.add_heading(f'1.{pos} PROJECT REQUIREMENTS',2)
            for t in policy.splitlines():doc.add_paragraph(t)
    doc.add_paragraph('-- End of Section --')
    data=io.BytesIO();doc.save(data)
    return data.getvalue()
