# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Exercise actual formula cells in memory. No submitted files are rewritten."""
from test_outputs import load,rewrite,Path,ZipFile,BytesIO
from xml.etree import ElementTree as ET
from collections import Counter
import sys,re,subprocess,tempfile
from delivery import check_command

def data():
    for path in sorted(Path(__file__).parent.glob('artifacts/*/files/**/*.zip')):
        with ZipFile(path) as z:
            for name in z.namelist():
                if name.endswith('.xlsx'):yield name,z.read(name)

async def handoff(path,original,broken,remote):
    from harness import audited_run
    class Workspace:
        instruction='Save the workbook.'+(' Upload it.' if remote else '')
        mcp_servers=['mock'] if remote else []
        calls=0
        def time_left(self):return 600
        async def log(self,msg):pass
        async def exec(self,cmd,timeout_sec):
            r=subprocess.run(['sh','-c',cmd],capture_output=True,text=True,timeout=timeout_sec)
            return {'exit_code':r.returncode,'output':r.stderr}
        async def run(self,session,prompt):
            self.calls+=1
            if self.calls==2:
                assert not remote and 'broken #REF!' in prompt and 'Do not post' in prompt
            path.write_bytes(broken if self.calls==1 else original)
            return 'fixture',1
    trial=Workspace()
    answer=await audited_run(trial,trial.run,'first','task',[str(path)],None)
    assert trial.calls==(1 if remote else 2)
    assert answer.startswith('Local output failed') if remote else answer=='fixture'

def trial(check):
    n=Counter()
    for name,body in data():
        check.check_part(name,body)
        n['books']+=1
        with ZipFile(BytesIO(body)) as z:
            for part in z.namelist():
                if not part.startswith('xl/worksheets/') or not part.endswith('.xml'):continue
                sheet=z.read(part)
                for m in re.finditer(rb'<f>([^<>]*![^<>]*)</f>',sheet):
                    for key,f in [('lost',b"'Missing project tab'!A1"),('ref',b'SUM(#REF!,1)')]:
                        changed=rewrite(body,part,sheet[:m.start(1)]+f+sheet[m.end(1):])
                        n['tests']+=1
                        try:check.check_part(name,changed)
                        except ValueError as e:
                            assert 'formula names an absent' in str(e) or 'broken #REF!' in str(e)
                            n[key]+=1
                    if not n['commands'] and check.__file__==str(Path(__file__).parent/'inspect_archive.py'):
                        with tempfile.TemporaryDirectory() as tmp:
                            import asyncio
                            for remote in (False,True):asyncio.run(handoff(Path(tmp).resolve()/"result.xlsx",body,changed,remote))
                            for suffix in ['xlsx','zip']:
                                p=Path(tmp).resolve()/('result.'+suffix)
                                for content,expected in [(changed,1),(body,0)]:
                                    if suffix=='zip':
                                        with ZipFile(p,'w') as a:a.writestr(name,content)
                                    else:p.write_bytes(content)
                                    r=subprocess.run(['sh','-c',check_command(str(p))],capture_output=True)
                                    assert r.returncode==expected and (not expected or b'broken #REF!' in r.stderr),(r.returncode,r.stderr[-180:])
                                    n['commands']+=1
    print(n)
    return n

def controls():
    from inspect_archive import check_formulas
    root=ET.fromstring('<worksheet><c r="B4"><f/><v/></c></worksheet>')
    cell=root[0]
    for expr in ['IFERROR(#DIV/0!,B5)','SUM(Inputs!B5:B6)',"'O''Brien'!A1",'IF(A1,"#REF!","ACME!B4")',
                 'SUM(Inputs:End!C4)',"'[External.xlsx]Data'!A1",'Table1[Parts!]',"数据!A1","'Tax #REF!'!B1",'IF(A1,"He said ""#REF!""",1)']:
        cell[0].text=expr
        check_formulas(root,'fixture',{'inputs',"o\'brien",'数据','tax #ref!'})
    cell.set('t','e')
    cell[0].text='1/B3'
    for error in ['#REF!','#DIV/0!','#NAME?','#NUM!','#VALUE!','#NULL!']:
        cell[1].text=error
        try:check_formulas(root,'fixture',set())
        except ValueError as e:assert 'B4 cached formula error' in str(e)
        else:raise AssertionError(error)
    cell[1].text='#N/A'
    check_formulas(root,'fixture',set())

if __name__=='__main__':
    controls()
    from inspect_archive import formula_candidate
    sheet=ET.fromstring('<worksheet><c r="F7"><f>E7*Rates!D7</f></c><c r="F8"><f>E8*#REF!D8</f></c><c r="F9"><f>E9*Rates!D9</f></c></worksheet>')
    assert 'F8=E8*Rates!D8' in formula_candidate(sheet,sheet[1],{'rates'})
    assert not formula_candidate(sheet,sheet[1],{'other'})
    for v in ('E8*Rates!D9','E9*Rates!D10','E9*Rates!C9','E9*Costs!D9','E9*Rates!$D$9','SUM(E9)','F9*Rates!D9',''):
        sheet[2][0].text=v
        assert not formula_candidate(sheet,sheet[1],{'rates','costs'})
    if len(sys.argv)>1:trial(load(Path(sys.argv[1])))
    n=trial(load(Path(__file__).parent))
    assert n['commands']==4 and n['tests'] and n['lost']+n['ref']==n['tests']
