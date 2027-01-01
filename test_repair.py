# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Offline tests for the general fallback, using simulated workspace responses."""
import asyncio
from delivery import local_outputs
from harness import audited_run

name='/filesystem/Delivery.docx'
class Workspace:
    def __init__(self,case):
        self.case=case
        self.instruction='Save the finished record as '+name+'.'
        self.mcp_servers=['mock'] if case.startswith('service') else []
        if case=='service_send':self.instruction+=' Send via email.'
        if case=='service_upload':self.instruction+=' Upload to the project.'
        self.runs=0
        self.checks=0

    def time_left(self):return 900
    async def log(self,s):pass
    async def exec(self,cmd,timeout_sec):
        assert name in cmd and 'test -f' in cmd
        self.checks+=1
        exit_code=0 if self.case in ('good','arithmetic') or (self.runs==2 and self.case!='broken') else 125 if self.case=='unknown' else 1
        return dict(exit_code=exit_code,output='format error' if exit_code else 'Review worksheet arithmetic 1' if self.case=='arithmetic' else '')
    async def run(self,session,prompt):
        self.runs+=1
        if self.runs>1:assert 'Do not post' in prompt and name in prompt
        return 'attempt '+str(self.runs),1

async def main():
    for text in ('Read ','Optional: save as ','Do not save as ','If approved, save as ','You may save as '):
        assert not local_outputs(text+name)
    for item in ('/filesystem/../copy.docx','/tmp/file.docx','/filesystem/.secret/f.docx',name+'.bak'):
        assert not local_outputs('Save it as '+item)
    for case,calls,expected in [('good',1,'attempt 1'),('missing',2,'attempt 2'),('broken',2,'Delivery remains'),('unknown',1,'Delivery unverified'),('arithmetic',1,'Delivery unverified'),('service_send',1,'Local output failed'),('service_upload',1,'Local output failed'),('service_read',2,'attempt 2')]:
        s=Workspace(case)
        message=await audited_run(s,s.run,s.instruction,s.instruction,[],None)
        assert s.runs==calls==s.checks and message.startswith(expected),case
    print('9 excluded paths, 8 fallback cases passed')

if __name__=='__main__':asyncio.run(main())
