# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Simulate file delivery without a model or changes to a project."""
import asyncio
from delivery import relative_outputs
from harness import audited_run

class Trial:
    def __init__(self,text,remote=False,broken=False):
        self.instruction=text
        self.mcp_servers=['mock'] if remote else []
        self.broken=broken
        self.checks=self.calls=0
    def time_left(self):return 600
    async def log(self,msg):pass
    async def exec(self,cmd,timeout_sec):
        assert 'test -f' in cmd and 'test -s' in cmd and 'report.docx' in cmd
        self.checks+=1
        return dict(exit_code=int(self.broken and self.calls==1),output='')
    async def run(self,session,text):
        self.calls+=1
        if self.calls>1:assert 'Do not post' in text
        return 'draft',1

async def test():
    excluded=['Do not save as report.docx.', 'Never save it as report.docx.',
        'Optional: save it as report.docx.', 'Save it as report.docx, if approved.',
        'Return your work as a Word file named report.docx, filed in the document store.',
        'The input was saved as report.docx.', 'Save as report.docx or other.docx.',
        'Save as report.docx. Save as other.docx.', 'Read report.docx.',
        'If authorized, save as report.docx.', 'Do not write to report.docx.',
        'Save as https://internal/report.docx.', 'Save as ../report.docx.',
        'Save as report.docx.bak.', 'Save as .cache/report.docx.',
        'Save as /tmp/report.docx.', 'Save as template/report.docx.',
        'Optional:\nSave as report.docx.', 'Do not\nsave as report.docx.',
        'Save as report.docx, or use a different name.',
        'Save as report.docx. Upload it to the shared drive.']
    assert not any(map(relative_outputs,excluded))
    for remote in (True,False):
        for prefix in ['Save it as ', 'Prepare a memo, saved as reports/', 'Return your work as a single Word document named ']:
            for broken in (True,False):
                s=Trial(prefix+'report.docx.',remote,broken)
                result=await audited_run(s,s.run,s.instruction,s.instruction,[],None)
                assert s.calls==1+int(not remote and broken)
                assert s.checks==(0 if remote else s.calls)
                assert result=='draft'
    print(len(excluded),'exclusions, 12 simulated fallback trials passed')

if __name__=='__main__':asyncio.run(test())
