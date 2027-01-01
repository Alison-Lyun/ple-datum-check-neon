# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Only non-streaming model requests. Never retry tool calls or file writes."""
import http.client, json, os, time, urllib.error, urllib.request

def complete(payload,timeout):
    endpoint=os.environ['MODEL_BASE_URL'].rstrip('/')+'/chat/completions'
    headers={'Authorization':'Bearer '+os.environ['MODEL_API_KEY'],'Content-Type':'application/json'}
    source=json.dumps(payload).encode()
    until=time.monotonic()+timeout
    for attempt in range(3):
        remaining=until-time.monotonic()
        if remaining<=0:raise TimeoutError('Completion request expired')
        delay=2**attempt
        try:
            req=urllib.request.Request(endpoint,data=source,headers=headers)
            with urllib.request.urlopen(req,timeout=remaining) as response:
                result=json.load(response)
            if isinstance(result,dict) and (result.get('error') or result.get('promptFeedback')):
                raise ValueError('Model gateway rejected response')
            choices=result.get('choices') if isinstance(result,dict) else None
            if not (isinstance(choices,list) and choices and isinstance(choices[0],dict)
                    and choices[0].get('finish_reason')):
                raise ConnectionError('No completed model turn')
            if choices[0]['finish_reason']!='stop':
                # Preserve usage and the terminal reason, never act on partial text.
                choices[0]['message']={'content':''}
            return result
        except urllib.error.HTTPError as exc:
            if exc.code not in (408,429) and not 500<=exc.code<600:raise
            hint=(exc.headers or {}).get('Retry-After','')
            exc.close()
            if hint:
                try:delay=max(delay,float(hint))
                except ValueError:raise exc
                if delay>30:raise
            if attempt==2 or time.monotonic()+delay>=until:raise
        except (TimeoutError,ConnectionError,urllib.error.URLError,http.client.IncompleteRead,
                json.JSONDecodeError,UnicodeDecodeError):
            if attempt==2 or time.monotonic()+delay>=until:raise
        time.sleep(delay)
