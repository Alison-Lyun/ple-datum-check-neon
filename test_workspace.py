# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Offline local exec failure drills. Optional argument: authorized dev tasks root."""
import asyncio, os, re, sys
from pathlib import Path
from unittest.mock import patch
from taskbridge import Cancelled,TaskError
from harness import dispatch

class Workspace:
    workdir='/filesystem'
    instruction='Analyze measurements in inputs/field.csv and write `output/check.json`.'
    def __init__(self,fail=0,exception=TaskError):
        self.fail=fail
        self.exception=exception
        self.calls=self.runs=self.checks=0
        self.mcp_servers=[]
    async def log(self,*args):pass
    def time_left(self):return 3000
    async def exec(self,command,timeout_sec):
        self.calls+=1
        if self.calls==self.fail:raise self.exception('injected failure')
        return dict(exit_code=1,output='')
    async def read_file(self,*args):raise TaskError('no files in simulation')
    async def run(self,session,prompt):
        assert session is self
        self.runs+=1
        return 'fallback',1

class Audit(Workspace):
    async def exec(self,command,timeout_sec):
        if 'test -f' not in command:return await super().exec(command,timeout_sec)
        self.checks+=1
        if self.checks<=self.errors:raise TaskError('simulated failed inspection')
        return dict(exit_code=0,output='')

async def controls():
    for n in (0,1,2):
        s=Audit()
        s.errors=n
        reply=await dispatch(s,s.run)
        assert s.runs==1 and s.checks==min(2,n+1)
        assert (reply=='fallback')==(n<2)
    for prompt in [Workspace.instruction,'Use project.json to produce `output/site.ifc`.']:
        s=Workspace(1,Cancelled)
        s.instruction=prompt
        try:await dispatch(s,s.run)
        except Cancelled:pass
        else:raise AssertionError('Cancellation swallowed')
        assert s.calls==1 and not s.runs
    from local_commands import LocalCommands
    s=Workspace(1)
    result=await LocalCommands(s).exec('opaque operation')
    assert result['exit_code']==125 and result['request_failed'] and s.calls==1
    print('Read-only retry, persistent failure, cancellation and no command replay passed')

async def sweep(root):
    # Exercise dispatch only. No tools, task containers, service clients or models.
    for failure in range(5):
        reached=failed=0
        for path in sorted(root.glob('*/instruction.md')):
            s=Workspace(failure)
            s.instruction=path.read_text()
            env=(path.parent/'environment/Dockerfile').read_text()
            s.workdir=re.findall('(?im)^WORKDIR (.*)',env)[-1].strip()
            try:await dispatch(s,s.run)
            except TaskError:failed+=1
            reached+=s.calls>=max(1,failure)
        print('injection',failure,'reached',reached,'unhandled',failed)
        assert failed==0

if __name__=='__main__':
    with patch.dict(os.environ,{'DATUM_AUDIT':'on','DATUM_PREVIEW':'on'}),patch('urllib.request.urlopen',side_effect=OSError('offline')):
        asyncio.run(controls())
        if len(sys.argv)>1:asyncio.run(sweep(Path(sys.argv[1])))
