# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Rebuild copies of real exports in RAM. Never modify a submitted file."""
from collections import Counter
from contextlib import redirect_stdout
from io import BytesIO,StringIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import asyncio,csv,math,random,re
from inspect_archive import check_part,validate,csv_rows,literal_rows,review_series
from test_outputs import rewrite
from harness import audited_run

def warnings(name,data):
    with redirect_stdout(StringIO()) as output:check_part(name,data)
    return output.getvalue().splitlines()

def variants(name,data):
    if name.endswith('.csv'):
        matrix=list(csv.reader(StringIO(data.decode('utf-8-sig'))))
        def replace(i,k,value):
            old=matrix[i-1][k-1]
            matrix[i-1][k-1]=str(value)
            out=StringIO()
            csv.writer(out).writerows(matrix)
            matrix[i-1][k-1]=old
            return out.getvalue().encode()
        yield name,list(csv_rows(matrix[1:])),replace
    elif name.endswith('.xlsx'):
        with ZipFile(BytesIO(data)) as wb:
            for part in sorted(wb.namelist()):
                if not re.fullmatch(r'xl/worksheets/sheet\d+.xml',part):continue
                xml=wb.read(part)
                rows=list(literal_rows(ET.fromstring(xml)))
                def replace(i,k,value):
                    pattern=rb'(<c\b[^>]*\br="'+(k+str(i)).encode()+rb'"[^>]*>\s*<v>)[^<]+(</v>)'
                    changed,n=re.subn(pattern,lambda m:m[1]+str(value).encode()+m[2],xml)
                    assert n==1
                    return rewrite(data,part,changed)
                yield name+'/'+part,rows,replace

def run(folder,seed,factor):
    rng=random.Random(seed)
    c=Counter()
    for path in sorted(folder.glob('*/files/**/*.zip')):
        with redirect_stdout(StringIO()) as base:validate(path)
        c['packages']+=1
        c['base warnings']+=len(base.getvalue().splitlines())
        with ZipFile(path) as z:
            for name in sorted(z.namelist()):
                data=z.read(name)
                for part,rows,patch in variants(name,data):
                    c['tables']+=1
                    cells={}
                    for i,row in rows:
                        for k,v in row.items():
                            if math.isfinite(v) and .01<abs(v)<1e8:cells.setdefault(k,[]).append((i,v))
                    for k,options in cells.items():
                        i,v=rng.choice(options)
                        issues=warnings(name,patch(i,k,factor*v))
                        old=any(w.startswith('Review worksheet arithmetic ') for w in issues)
                        alerts=[w for w in issues if w.startswith('Review numeric series ')]
                        match=any(f'{part[-75:]} row {i} columns ' in w and str(k) in w.split(' columns ')[1].split()[0].split(',') for w in alerts)
                        c['perturbations']+=1
                        c['arithmetic']+=int(old)
                        c['combined']+=int(old or match)
                        c['mislocalized']+=int(bool(alerts) and not match)
    print(seed,factor,c,flush=True)
    assert c['perturbations'] and not c['mislocalized']
    return c

async def simulated():
    from test_repair import Workspace
    class Check(Workspace):
        async def exec(self,cmd,timeout_sec):
            return dict(exit_code=0,output='Review numeric series cost.csv row 11 columns 2,3,4 row relation among 18')
    s=Check('good')
    answer=await audited_run(s,s.run,s.instruction,s.instruction,[],None)
    assert 'Confirm units' in answer and s.runs==1

async def review():
    from test_multimodal import Session
    from unittest.mock import patch
    import workbook,os
    s=Session()
    s.files=[]
    s.instruction="Save as output/bid.zip."
    note='Review numeric series cost.csv row 11 columns 2,3,4 row relation among 18'
    for alerts,calls in [([''],1),([note,note],2),([note,''],2)]:
        log=[]
        async def inspect(*args):
            return dict(exit_code=0,output=alerts[len(log)-1])
        def reply(messages,cap):
            if log:assert note in messages[-1]['content'] and 'independent' in messages[-1]['content']
            log.append(cap)
            return dict(choices=[dict(finish_reason='stop',message=dict(content='print('+str(len(log))+')'))])
        with patch.dict(os.environ,MODEL_NAME='local'),patch('workbook.verify',inspect),patch('workbook.ask_window',reply):
            answer=await workbook.solve(s,['output/bid.zip'],'')
        assert len(log)==calls and answer and (note in answer)==bool(alerts[-1])

if __name__=='__main__':
    asyncio.run(review())
    asyncio.run(simulated())
    folder=Path(__file__).resolve().parent/'artifacts'
    for seed,factor in [(35,10),(36,10),(37,.1),(38,2)]:
        run(folder,seed,factor)
