# Copyright 2026 Datum Check contributors. Apache-2.0.
import re,shlex
from pathlib import Path
from delivery import check_command
from taskbridge import TaskError

def command(*args):
    return shlex.join(['python3','-c',Path(__file__).with_name('verify_program.py').read_text(),*args])

async def before(s,paths):
    if len(paths)!=1 or not paths[0].endswith('.py') or s.mcp_servers:return None
    p=paths[0]
    try:res=await s.exec(command(p),timeout_sec=10)
    except TaskError:return None
    stamp=res.get('output','').strip()
    if res.get('exit_code')!=0 or not re.fullmatch('absent|[0-9a-f]{64}',stamp):return None
    ext=''
    if re.search(r'(?i)standalone|self.contained',s.instruction) and 'sys.argv[1]' in s.instruction:
        types=set(re.findall(r'(?i)\bdefault\s+[`\w./-]+\.(ifc|json)\b',s.instruction.lower()))
        if len(types)==1:ext=types.pop()
    return p,stamp,ext

async def verify(s,p,prior):
    if prior and prior[0]==p:
        seconds=min(300,max(1,int(s.time_left() or 0)-100))
        return await s.exec(command(*prior,str(seconds)),timeout_sec=seconds+60)
    return await s.exec(check_command(p,s.instruction),timeout_sec=15)
