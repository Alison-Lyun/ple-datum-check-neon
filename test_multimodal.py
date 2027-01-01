# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Exercise the actual HTTP request builder offline, without a model or workspace."""
import asyncio, base64, io, json, os, urllib.error
from unittest.mock import patch
import workbook

PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
class Session:
    mcp_servers={}
    workdir='/work'
    def time_left(self):return 1200
    async def log(self,*args):pass
    async def usage(self,*args):pass
    async def exec(self,cmd,**kwargs):
        return dict(exit_code=0,output=json.dumps(self.files))
    async def read_file(self,path):return PNG

def replay(count=1,detail=True,ext='zip',faults=(),members=True):
    s=Session()
    s.files=[f'job/input/{i}.png' for i in range(count)]
    path='job/output/work.'+ext
    s.instruction=f'Read PNG drawings. Save as `{path}`.'
    if members:s.instruction+='\n## What to deliver\n1. `bill.xlsx`\n2. `plan.pdf`'
    log=[]
    def post(req,timeout):
        messages=json.loads(req.data)['messages']
        c=messages[1]['content']
        parts=c if isinstance(c,list) else [dict(type='text',text=c)]
        valid=all(isinstance(p,dict) and p.get('type') in ('text','image_url') for p in parts)
        log.append((valid,sum(p.get('type')=='image_url' for p in parts if isinstance(p,dict)),
                    'Package checklist' in parts[0]['text'] and 'bill.xlsx\nplan.pdf' in parts[0]['text']))
        def reject(code,msg):
            raise urllib.error.HTTPError(req.full_url,code,'rejected',{},io.BytesIO(msg.encode()))
        if not valid:reject(400,'invalid content part')
        if len(log)<=len(faults):reject(*faults[len(log)-1])
        return io.BytesIO(b'{"choices":[{"finish_reason":"stop","message":{"content":{"stop":true}}}]}')
    env=dict(MODEL_BASE_URL='https://mock.invalid',MODEL_API_KEY='offline',MODEL_NAME='gemini-test',DATUM_IMAGES='auto',DATUM_DETAIL='on')
    with patch.dict(os.environ,env),patch('sheets.detail',return_value=PNG if detail else None),patch('urllib.request.urlopen',post):
        asyncio.run(workbook.solve(s,[path],''))
    return log

if __name__=='__main__':
    cases=[replay(n,z) for n in (1,2,4,8) for z in (False,True)]
    print('valid initial requests with drawings and checklist:',sum(v and i>0 and c for ((v,i,c),*_) in cases),'/',len(cases),cases[0])
    assert all(len(a)==1 and a[0]==(True,n*(1+z),True) for a,(n,z) in zip(cases,[(n,z) for n in (1,2,4,8) for z in (False,True)]))
    assert replay(0)==[(True,0,True)]
    assert replay(ext='py')==replay(members=False)==[(True,2,False)]
    assert replay(faults=[(413,'size')])==[(True,2,True),(True,1,True)]
    assert replay(faults=[(415,'unsupported image')])==[(True,2,True),(True,0,True)]
    assert replay(faults=[(400,'context length')]*2)==[(True,i,True) for i in [2,1,0]]
    for code in (400,401,403,404):assert len(replay(faults=[(code,'invalid key')]))==1
    messages=[dict(role='system',content='rules'),dict(role='user',content='brief')]
    for i in range(3):
        messages.extend([dict(role='assistant',content='x'*10000),dict(role='user',content='error '+str(i))])
    err=urllib.error.HTTPError('offline',400,'context',{},io.BytesIO(b'context_length_exceeded'))
    with patch('workbook.ask',side_effect=[err,'ok']) as mock:
        assert workbook.ask_window(messages,700)=='ok' and mock.call_count==2
    assert len(messages)==3 and messages[1]['content']=='brief' and messages[-1]['content'].endswith('error 2')
    print('passed controls, rejection handling and feedback retention')
