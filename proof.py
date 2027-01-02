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

def series_note(result):
    """A statistical discrepancy cannot justify an automatic rewrite."""
    lines=(result.get('output') or '').splitlines()
    for line in lines:
        hit=re.fullmatch(r'Review formula row ([a-zA-Z0-9./_-]{1,75}) ([A-Z]{1,3}[1-9][0-9]{0,6}) ([0-9]{1,3}) ([0-9]{1,7}) ([0-9]{1,7})',line)
        if hit:
            part,cell,k,got,peer=hit.groups()
            return f' Check {part} {cell}. Reference {k} uses row {got}. Nearby formulas suggest row {peer}. Verify exceptions against the source before editing.'
    for line in lines:
        if re.fullmatch(r'Review numeric series [a-zA-Z0-9./_-]{1,75} row [0-9]{1,7} columns [A-Z0-9,]{1,16} (?:scale|row relation) among [0-9]{1,4}',line):
            return ' '+line+'. Possible exception. Confirm units and specifications from source records before changing any value.'
    return ''

async def verify(s,p,prior):
    if prior and prior[0]==p:
        seconds=min(300,max(1,int(s.time_left() or 0)-100))
        return await s.exec(command(*prior,str(seconds)),timeout_sec=seconds+60)
    # This branch only inspects the file. The builder above can run user
    # code and must never be retried on an ambiguous execution failure.
    cmd=check_command(p,s.instruction)
    result=await s.exec(cmd,timeout_sec=15)
    if result.get('request_failed') and (s.time_left() or 0)>210:
        return await s.exec(cmd,timeout_sec=15)
    return result

def arithmetic_note(result):
    """Relay bounded cell references without retrying a successful write."""
    problems=[line for line in (result.get('output') or '').splitlines() if re.fullmatch(
                r'Review worksheet arithmetic [a-zA-Z0-9./_-]{1,85} [A-Z]{1,3}[0-9]{1,7} [a-z]{1,32} [-+.e0-9]{1,22} [-+.e0-9]{1,22}',line)]
    if not problems:return ''
    return ' Arithmetic unverified. Check governing records. Member, cell, field, reported and computed values: '+' | '.join(problems[:3])
