# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Low-overhead path for a short, self-contained request to create one text file."""
import asyncio,csv,io,json,os,re,shlex,urllib.request
from pathlib import PurePosixPath

def choose(prompt,paths):
    if len(paths)!=1 or len(prompt)>900:return
    path=PurePosixPath(paths[0])
    if path.is_absolute() or len(path.parts)!=1 or path.suffix not in {'.csv','.txt','.md','.json'}:return
    if re.search(r'\b(?:reference|attached|input|dataset|drawing|read|retrieve|existing|update|inspect|edit|replace|revise|calculate|solve|analyze|verify|based on)\b',prompt,re.I):return
    if re.search(r'\d|\b(?:convert|area|volume|sum|multiply|average|units?|ratio|distance|length|difference)\b',prompt,re.I):return
    return str(path)

def generate(prompt):
    payload=dict(model=os.environ['MODEL_NAME'],messages=[
        dict(role='system',content="Produce the requested file only. Return its exact full text. No markup, no commentary, no code fences. A separate process will write this text to the given filename."),
        dict(role='user',content=prompt)],max_tokens=720,temperature=0)
    req=urllib.request.Request(os.environ['MODEL_BASE_URL'].rstrip('/')+'/chat/completions',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+os.environ['MODEL_API_KEY']})
    with urllib.request.urlopen(req,timeout=90) as res:return json.load(res)

def valid(path,text):
    if '[destination]' in text or text.strip().strip("`") == path or not text.strip() or 'NEED_TOOLS' in text or text.startswith('```'):return False
    if path.endswith('.json'):json.loads(text)
    if path.endswith('.csv'):
        rows=list(csv.reader(io.StringIO(text),strict=True))
        if not rows or not rows[0] or len(set(rows[0]))!=len(rows[0]) or any(len(r)!=len(rows[0]) for r in rows):return False
    return True

async def create(session,paths):
    if session.mcp_servers or (session.time_left() or 0)<180:return
    path=choose(session.instruction,paths)
    if not path:return
    quoted=shlex.quote(path)
    result=await session.exec(f'test ! -e {quoted} && test ! -L {quoted}',timeout_sec=5)
    if result.get('exit_code')!=0:return
    try:
        # Keep transport parameters out of the model's file body.
        prompt=session.instruction.replace(path,"[destination]",1)
        prompt=re.split(r"(?i)\b(?:when|after) (?:the |this )?(?:file|document) (?:exists|is saved|is created|is written)",prompt)[0]
        doc=await asyncio.to_thread(generate,prompt)
        u=doc.get('usage') or {}
        await session.usage(os.environ['MODEL_NAME'],u.get('prompt_tokens',0),u.get('completion_tokens',0),(u.get('prompt_tokens_details') or {}).get('cached_tokens',0))
        item=doc['choices'][0]
        text=item['message'].get('content') or ''
        if item['finish_reason']!='stop' or not isinstance(text,str) or not valid(path,text):return
    except (KeyError,IndexError,OSError,ValueError,csv.Error):return
    data=(text.rstrip('\n')+'\n').encode()
    await session.write_file(path,data)
    if await session.read_file(path)!=data:return
    match=re.search(r'\breply with (?:the word )?[`"\x27]?([A-Za-z0-9_-]+)\b',session.instruction,re.I)
    return match[1] if match else 'Created and read back '+path
