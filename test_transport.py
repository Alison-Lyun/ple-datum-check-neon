# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Exercise direct model calls with a fake transport, offline."""
import io, json, os, urllib.error
from unittest.mock import patch
from completion_transport import complete
import workbook,shortform,report

def turn(reason='stop'):
    return io.BytesIO(json.dumps({'choices':[dict(finish_reason=reason,message={'content':'ok'})]}).encode())

def error(status,after=''):
    return urllib.error.HTTPError('https://offline.invalid',status,'error',{'Retry-After':after},io.BytesIO())

def test():
    with patch.dict(os.environ,dict(MODEL_NAME='gemini-4-neon',MODEL_BASE_URL='https://offline.invalid',MODEL_API_KEY='offline')),patch('time.sleep') as sleep:
        for failure in [error(429),error(503),error(408),TimeoutError(),ConnectionResetError(),turn(None),io.BytesIO(b'{"choices":[')]:
            with patch('urllib.request.urlopen',side_effect=[failure,turn()]) as send:
                assert complete({},10)['choices'][0]['message']['content']=='ok'
                assert send.call_count==2
        sleep.reset_mock()
        with patch('urllib.request.urlopen',side_effect=[error(503),error(429,'3'),error(500)]) as send:
            try:complete({},10)
            except urllib.error.HTTPError as exc:assert exc.code==500
            else:raise AssertionError('infinite retry')
            assert send.call_count==3 and [c.args[0] for c in sleep.call_args_list]==[1,3]
        for failure in [error(401),error(400),error(429,'31'),error(503,'20')]:
            with patch('urllib.request.urlopen',side_effect=failure) as send:
                try:complete({},10)
                except urllib.error.HTTPError:pass
                else:raise AssertionError('request should have failed')
                assert send.call_count==1
        for reason in ['length','content_filter']:
            with patch('urllib.request.urlopen',return_value=turn(reason)) as send:
                assert not complete({},10)['choices'][0]['message']['content']
                assert send.call_count==1
        for action,effort,budget in [
            (lambda:workbook.ask([],16),'low',16384),
            (lambda:workbook.ask([],700),None,32768),
            (lambda:shortform.generate('Write a line.'),'low',4096),
            (lambda:report.completion('Draft a memo.',{}),'medium',16384)]:
            with patch('urllib.request.urlopen',side_effect=[error(503),turn()]) as send:
                action()
                a,b=[c.args[0].data for c in send.call_args_list]
                assert a==b
                req=json.loads(a)
                assert req.get('reasoning_effort')==effort and req['max_tokens']==budget
        os.environ['MODEL_NAME']='local'
        with patch('urllib.request.urlopen',return_value=turn()) as send:
            workbook.ask([],16)
            assert json.loads(send.call_args.args[0].data)==dict(model='local',messages=[],max_tokens=16)
    print('Transient faults, permanent errors, time budget and four request paths passed')

if __name__=='__main__':test()
