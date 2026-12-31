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
    def omit(t):
        return re.search(r'(?i)\b(?:medical facilities|healthcare facilities|naval|navy|air force|motor control centers?|busway|cable trays?|hazardous locations|residential|photovoltaic|400 hz|270 v dc|load centers?|paralleling switchgear|natural gas|biodiesel|lighting control panels?|medium voltage|wireless lighting|networked lighting|photometric plans?|photometric calculations|sample luminaires|marine corps|design-build|salt spray)\b',t)
    def resolve(node):
        # Resolve technical clauses against the active owner and bus records.
        temp,=floats(r'interior (\d+) K',out.opr['5.6'])
        ground,=floats(r'(\d+) ohms',out.rule['6.1'])
        years,=floats(r'LED luminaires (\d+)',out.opr['6.2'])
        raw=fragment(node)
        if any(squash(fragment(c)) not in out.manual for c in node.iter('SRF')):return ''
        txt=tailor(raw,policy)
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
        return out.cross(txt)
    def walk(node,idx,depth=0):
        counter=0;item=0;body=[]
        for c in node:
            if c.tag=='SPT':
                ttl=resolve(c.find('TTL')) if c.find('TTL') is not None else ''
                if not ttl:continue
                sub=idx+'.'+str(counter+1)
                more=walk(c,sub,depth+1)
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
    for i,part in enumerate(tree.findall('PRT'),1):
        doc.add_heading(['','PART 1   GENERAL','PART 2   PRODUCTS','PART 3   EXECUTION'][i],1)
        blocks=walk(part,str(i))
        if not blocks:doc.add_paragraph('Not used.')
        if i==1:
            cited=' '.join(fragment(n) for n in tree.iter('TXT'))+' '+policy
            candidates=[squash(fragment(n)) for n in tree.findall('.//REF/RID')]
            blocks=[(level,text) for level,text in blocks if not (re.search(r'\bUFC\s',text) or any(text.startswith(name+' ') and name not in cited for name in candidates))]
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
