# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Literal text export from a named read-only MCP tool, without model transcription."""
import asyncio,re,shlex
from pathlib import PurePosixPath

def select(prompt,tools):
    if len(prompt)>750 or not re.search(r'\b(call|invoke|use|query|fetch|run)\b',prompt,re.I):return
    if re.search(r'\b(avoid|never|unless|must not|do not (?:use|invoke|call)|convert|filter|change|translate|summarize|redact|append|uppercase|lowercase|edit|overwrite|delete|remove|send|publish)\b',prompt,re.I):return
    if not re.search(r'\b(verbatim|as[- ]is|entire content|exact (?:text|result|response)|unmodified|unchanged|raw output)\b',prompt,re.I):return
    found=[t for t in tools if re.search(r'(?<![\w.-])'+re.escape(t['name'])+r'(?![\w-]|\.\w)',prompt)]
    if len(found)!=1:return
    t=found[0]
    schema=t.get('inputSchema') or {}
    if schema.get('type')!='object' or schema.get('properties') or schema.get('required'):return
    annotations=t.get('annotations') or {}
    if annotations.get('destructiveHint') or annotations.get('readOnlyHint') is False:return
    desc=t.get('description','')
    if not annotations.get('readOnlyHint') and not re.match(r'^(returns?|lists?|reads?|retrieves?|gets?)\b',desc,re.I):return
    if re.search(r'\b(?:create|update|delete|send|post|write|modify|rotate|revoke|reset|submit|push|publish)s?\b',re.sub('_',' ',t['name']+' '+desc),re.I):return
    return t['name']

async def export(session,paths,client=None):
    if len(session.mcp_servers)!=1 or len(paths)!=1 or (session.time_left() or 0)<180:return
    p=PurePosixPath(paths[0])
    if len(p.parts)!=1 or p.suffix not in {'.txt','.md','.log'} or p.name.startswith('.'):return
    if client is None:
        from taskbridge import MCPClient
        client=MCPClient(session,session.mcp_servers[0]['url'],timeout_sec=15)
    async def fetch():
        await client.initialize()
        name=select(session.instruction,await client.list_tools())
        if not name:return
        q=shlex.quote(str(p))
        check=await session.exec(f'test ! -e {q} && test ! -L {q}',timeout_sec=5)
        if check.get('exit_code')!=0:return
        res=await client.call_tool(name,{})
        content=res.get('content',[])
        if res.get('isError') or len(content)!=1 or content[0].get('type')!='text':return
        text=content[0].get('text','')
        if not text.strip() or len(text)>64000:return
        if re.search(r'\bsingle (word|token)\b',session.instruction,re.I) and len(text.split())!=1:return
        return text.encode()
    try:data=await asyncio.wait_for(fetch(),40)
    except Exception:return
    if not data:return
    await session.write_file(str(p),data)
    if await session.read_file(str(p))!=data:return
    reply=re.search(r'\breply with (?:the word )?[`"\x27]?([A-Za-z0-9_-]+)\b',session.instruction,re.I)
    return reply[1] if reply else 'Copied the service response to '+str(p)+' and verified the bytes.'
