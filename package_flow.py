# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Offer a measurement tool for raster-based material takeoffs."""
import asyncio,os,shlex,json,re
from pathlib import Path,PurePosixPath

async def measure(s,paths):
    if len(paths)!=1 or not paths[0].endswith('.zip'):return
    if not re.search(r'(?i)\b(takeoff|quantity survey|material estimate)\b',s.instruction):return
    dest=PurePosixPath(paths[0])
    if dest.is_absolute() or '..' in dest.parts or dest.parent.name!='output':return
    root=dest.parent.parent
    try:
        check=await s.exec('test -f '+shlex.quote(str(root/'task.md'))+' && test ! -e '+shlex.quote(str(dest)),timeout_sec=10)
        if check.get('exit_code')!=0:return
        # Establish the quantity basis from the user's contract. Never let
        # arbitrary model text enter the shell or the assembly schedule.
        from workbook import ask
        prompt=s.instruction
        if not re.search(r'(?i)legend',prompt) or not re.search(r'(?i)carton',prompt):return
        res=await asyncio.to_thread(ask,[dict(role='system',content='Identify the pricing basis from the brief. State NET if the price band is determined using required quantity, GROSS if using rounded purchase quantity, or UNKNOWN. Return one word only.'),dict(role='user',content=prompt[:7600])],12)
        u=res.get('usage') or {}
        await s.usage(os.environ['MODEL_NAME'],u.get('prompt_tokens',0),u.get('completion_tokens',0),(u.get('prompt_tokens_details') or {}).get('cached_tokens',0))
        advice=res['choices'][0]['message']['content'].strip()
        if re.match(r'(?i)^[* ]*gross\b',advice):return
        await s.log('Measuring raster plan symbols and checking procurement bands')
        body='\n'.join(Path(__file__).with_name(f+'.py').read_text().split('if __name__==')[0] for f in ['inspect_archive','bundle','raster','overlap','keynotes','quantities','estimate'])
        body+='\nroot=Path(sys.argv[1]);assert not any(p.is_symlink() for p in [root,*root.parents]);(root/"task.md").read_text();estimate(root.resolve(),Path(sys.argv[2]))'
        res=await s.exec(shlex.join(['python3','-c',body,str(root),str(dest)]),timeout_sec=550)
        if res.get('exit_code')!=0:
            await s.log('Raster estimation could not establish a complete package: '+res.get('output','')[-220:])
            return
        data=json.loads(res['output'])
        await s.log('Reopened and checked '+str(len(data['files']))+' package members')
        return 'Saved '+str(dest)+' as a provisional estimate. Check drawing notes, bay labels, overlaps and wall assignments before procurement. '+json.dumps(data)[:900]
    except Exception as exc:
        await s.log('Failed measurement: '+type(exc).__name__)
        return
