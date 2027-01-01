# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Exercise the authenticated drawing relay without network or model access."""
import asyncio,json,os
from unittest.mock import patch
from drawing_view import DrawingRelay,params
from test_multimodal import PNG
import base64
class Session:
    workdir='/filesystem'
    calls=0
    def time_left(self):return 1200
    async def exec(self,cmd,timeout_sec):
        assert 'details.pdf' in cmd
        return dict(exit_code=0,output=base64.b64encode(PNG).decode())
    async def usage(self,*args):
        assert args[1:]==(12,4,0)
        self.calls+=1

def respond(body,timeout):
    assert body['model']=='gemini-4-neon'
    assert body['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/png;base64,')
    return dict(choices=[dict(message=dict(content='observed'))],usage=dict(prompt_tokens=12,completion_tokens=4))

async def test():
    session=Session()
    args=dict(path='details.pdf',question='Read the marked label.')
    for change in [dict(path=p) for p in ('../x.png','tools/x.png','tests/x.pdf','/etc/x.png','.hidden/a.pdf','script.py')]+[dict(page=0),dict(page=1.5),dict(box=[1,0,0,1]),dict(box=[0,0,float('nan'),1]),dict(question='')]:
        try:params(dict(args,**change),session.workdir)
        except ValueError:continue
        raise AssertionError(change)
    body=json.dumps(args).encode()
    with patch.dict(os.environ,MODEL_NAME='gemini-4-neon'),patch('completion_transport.complete',respond):
        for i in range(5):
            relay=DrawingRelay(session)
            assert (await relay._route('POST','/bad/drawing','',{},body))[0]==404
            code,_,data=await relay._route('POST','/'+relay.token+'/drawing','',{},body)
            assert code==200 and json.loads(data)['ok']==(i<4)
        assert session.calls==4
        os.environ['MODEL_NAME']='other'
        assert (await relay._route('POST','/'+relay.token+'/drawing','',{},body))[0]==404
    print('Input exclusions, relay scope, image request, usage and four-view limit passed')
if __name__=='__main__':asyncio.run(test())
