# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Offline synthetic regression tests. Run python test_handoff.py with websockets installed."""
import asyncio,base64
from datetime import datetime
from queue_evidence import balance,D
from commission_flow import restricted,records
from unittest.mock import patch
from copy import deepcopy

from casework import Desk,capacity_handoff
import os,workbook
def classify(messages,n):return dict(choices=[dict(message={'content':'REVIEW' if 'conflict-review' in messages[-1]['content'] else 'CLEAR'})],usage=dict(prompt_tokens=1,completion_tokens=1))
class Stub:
    async def usage(self,*args):pass
    instruction='record the call. close the case. correspondence folder.'
    async def read_file(self,p):return b'PK00testing'
    def __init__(self,fail):
        self.feeder='FDR-124'
        self.row=dict(id=52,subject='Pre-application '+self.feeder,status='New',description='Review capacity.'+(' Withdrawn' if fail=='changed' else 'conflict-review' if fail=='model' else ''))
        self.fail=fail
        if fail=='suffix':self.row['subject']+='0'
        self.history=[]
        self.reads=0
        self.uploaded=None
    def api(self):
        for provider,actions in {'openproject':{'list_work_packages':'page_size','get_work_package':'work_package_id','list_statuses':'','update_work_package':'work_package_id status_id description'},'nextcloud':{'list_files':'path','upload_file':'path content_base64','get_file_info':'path'}}.items():
            for name,fields in actions.items():
                yield self,dict(name=provider+'_'+name,inputSchema=dict(properties=dict(request=dict(properties={k:{} for k in fields.split()}))))
    async def call_tool(self,name,request):
        name=name.split('_',1)[1];p=request['request']
        if name=='list_work_packages':out=dict(work_packages=[self.row]*(2 if self.fail=='duplicate' else 1))
        if name=='list_work_packages' and self.fail=='partial':out['total']=2
        if name=='get_work_package':
            self.reads+=1
            if self.fail=='before' and self.reads==2:self.row['description']='New study'
            if self.fail=='late' and self.reads==5:self.row['status']='On hold'
            out=dict(work_package=self.row)
        if name=='list_statuses':out=dict(statuses=[dict(id=8,name='Closed',is_closed=True)])
        if name=='list_files':
            out=dict(files=[dict(type='folder',name='DER Office')] if p['path']=='/' else [dict(type='folder',name='Correspondence')] if p['path']=='/DER Office' else [dict(type='file',name='report.docx')] if self.fail=='exists' else [])
        if name=='upload_file':
            assert p['path']=='/DER Office/Correspondence/report.docx'
            self.history.append('upload')
            self.uploaded=base64.b64decode(p['content_base64'])
            assert self.uploaded==await self.read_file('')
            if self.fail=='timeout':raise TimeoutError()
            out={'success':True}
        if name=='get_file_info':
            out=dict(file=dict(name='report.docx',size=len(self.uploaded)+(self.fail=='short')))
            if self.fail=='race':self.row['status']='On hold'
        if name=='update_work_package':
            assert p['work_package_id']==52
            if 'status_id' in p:
                assert 'Follow-up' in self.row['description'] and p['status_id']==8
                self.history.append('close')
                self.row['status']='Closed'
            else:
                self.history.append('note')
                self.row['description']=p['description'] if self.fail!='lost' else ''
            out=dict(work_package=self.row)
        return dict(structuredContent=deepcopy(out))
async def run():
    for err,n in [('ok',3),('changed',0),('model',0),('duplicate',0),('exists',0),('timeout',1),('short',1),('race',1),('lost',2),('suffix',0),('before',0),('partial',0),('late',2)]:
        s=Stub(err);desk=Desk(list(s.api()))
        d=dict(site=s.feeder,output='report.docx',asof='01/01/2026',reason='hold',action='verify',sections=[('','body')]*4)
        try:result=await capacity_handoff(s,d,desk)
        except (ValueError,TimeoutError):result=None
        assert bool(result)==(err=='ok') and len(s.history)==n,(err,s.history)
        assert (s.row['status']=='Closed')==(err=='ok')
        print(err,s.history)
def ledger():
    def row(key,amount,day,status='Active',site='FDR-124'):
        return [key,None,None,amount,site,datetime(2025,1,day),status]
    rows=[[],row('old','99 MW',1),row('used','3 MW',7),row('late','1400 kW',9)]
    def run(extra):
        return balance(rows+extra,'FDR-124','01/01/2025','01/07/2025','01/10/2025',D(10),D(3),D(7))[-1]
    assert run([])==D('5.6')
    assert run([row('extra','250 kW',10)])==D('5.35')
    assert run([row('out','2 MW',8,'Withdrawn'),row('other','1 MW',9,site='ABC-150')])==D('5.6')
    for bad in [row('LATE','1 MW',9),row('extra','1 MW',11),row('new','1 MW',7),row('new','1 MW',9,'unknown')]:
        try:run([bad])
        except ValueError:continue
        raise AssertionError('invalid ledger accepted')
    assert restricted('Do not close the case.') and restricted('Read-only')
    try:records({'_embedded':{'elements':[]},'total':1},'work_packages')
    except ValueError:pass
    else:raise AssertionError('partial results accepted')
    print('Seven ledger cases passed')
if __name__=='__main__':
    ledger()
    with patch.dict(os.environ,MODEL_NAME='mock'),patch.object(workbook,'ask',classify):
        asyncio.run(run())
