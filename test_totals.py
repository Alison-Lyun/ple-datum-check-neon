# Copyright 2027 Datum Check contributors. Apache-2.0.
"""In-memory worksheet reader stress test. No task files are changed."""
from collections import Counter
from copy import deepcopy
from xml.etree import ElementTree as ET
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from contextlib import redirect_stdout
import asyncio,sys,importlib.util,io,re
from test_arithmetic import sheets
from inspect_archive import table_issues,check_part
from harness import audited_run

def encode(tree,style,ref=None):
    data=deepcopy(tree).find('{*}sheetData')
    header=data[0]
    if ref:
        node=data.find(f".//{{*}}c[@r='{ref}']/{{*}}v")
        node.text=str(10*float(node.text))
    pool=ET.Element('sst')
    if 'shared' in style:
        for c in header.findall('{*}c'):
            if c.get('t')!='inlineStr':continue
            label=''.join(x.text or '' for x in c.iterfind('.//{*}t'))
            for v in list(c):c.remove(v)
            c.set('t','s')
            ET.SubElement(c,'v').text=str(len(pool))
            ET.SubElement(ET.SubElement(pool,'si'),'t').text=label
    if 'title' in style:
        for r in data:
            row=str(int(r.get('r'))+1)
            r.set('r',row)
            for c in r.findall('{*}c'):c.set('r',re.sub('[0-9]+$',row,c.get('r')))
        prefix=ET.fromstring('<row r="1"><c r="A1" t="inlineStr"><is><t>Schedule</t></is></c></row>')
        data.insert(0,prefix)
    buf=BytesIO()
    with ZipFile(buf,'w') as z:
        z.writestr('[Content_Types].xml','<Types/>')
        z.writestr('_rels/.rels','<Relationships/>')
        z.writestr('xl/workbook.xml','<workbook><sheets><sheet name="Data"/></sheets></workbook>')
        wrapper=ET.Element('worksheet')
        wrapper.append(data)
        z.writestr('xl/worksheets/sheet1.xml',ET.tostring(wrapper))
        if len(pool):z.writestr('xl/sharedStrings.xml',ET.tostring(pool))
    return buf.getvalue()

def flags(reader,data):
    with redirect_stdout(io.StringIO()) as log:reader('table.xlsx',data)
    return [v for v in log.getvalue().splitlines() if v.startswith('Review worksheet arithmetic ')]

class Local:
    mcp_servers=[]
    instruction='Save as output/bid.xlsx'
    def __init__(self,alert):
        self.alert=alert
        self.calls=0
    async def exec(self,cmd,timeout_sec):
        return dict(exit_code=0,output=self.alert)
    async def log(self,*args):pass
    def time_left(self):return 1200
    async def reply(self,s,prompt):
        self.calls+=1
        assert self.calls==1
        return 'source review '+str(self.calls),3

async def route(alert):
    for kind in ['clean','conflict','service','short']:
        s=Local('' if kind=='clean' else alert)
        if kind=='service':s.mcp_servers=['simulated']
        if kind=='short':s.time_left=lambda:450
        result=await audited_run(s,s.reply,s.instruction,s.instruction,['output/bid.xlsx'],None)
        assert s.calls==1 and 'source review 1' in result
        assert (alert in result)==(kind!='clean')
        assert ('Arithmetic unverified' in result)==(kind!='clean')

async def test():
    readers={'new':check_part}
    if len(sys.argv)>1:
        spec=importlib.util.spec_from_file_location('old',Path(sys.argv[1])/'inspect_archive.py')
        mod=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        readers['before']=mod.check_part
    c=Counter()
    for path in sorted(Path(__file__).resolve().parent.glob('artifacts/*/files/**/*.zip')):
        with ZipFile(path) as archive:
            for n in archive.namelist():
                if not n.endswith('.xlsx'):continue
                for tree in sheets(archive.read(n)):
                    seen=set()
                    for key,ref,v,_,ok in table_issues(tree):
                        if key in seen or abs(v)<1 or not ok:continue
                        seen.add(key)
                        for style in ['plain','shared','title','shared-title']:
                            clean=encode(tree,style)
                            altered=encode(tree,style,ref)
                            for method,reader in readers.items():
                                assert not flags(reader,clean)
                                alerts=flags(reader,altered)
                                c[method,style]+=bool(alerts)
                                if method=='new':
                                    assert len(alerts)==1 and key in alerts[0]
                                    expected=re.sub('[0-9]+$',lambda m:str(int(m[0])+int('title' in style)),ref)
                                    assert alerts[0].split()[4]==expected
                                    await route(alerts[0])
                            c['trials']+=1
    print(c)
    assert c['trials']>0
if __name__=='__main__':asyncio.run(test())
