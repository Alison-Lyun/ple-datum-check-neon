# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Compare foundation portfolios for layered soil and common bearing elevations."""
import asyncio,os,shlex,json,re
from pathlib import Path,PurePosixPath

async def footing_study(s,paths):
    if len(paths)!=1 or not paths[0].endswith('.zip'):return
    dest=PurePosixPath(paths[0])
    if dest.is_absolute() or '..' in dest.parts or dest.parent.name!='output':return
    root=dest.parent.parent
    try:
        brief=root/'task.md'
        check=await s.exec('test ! -e '+shlex.quote(str(dest))+' && test ! -L '+shlex.quote(str(brief))+' && head -c 24000 '+shlex.quote(str(brief)),timeout_sec=15)
        if check.get('exit_code')!=0:return
        request=(s.instruction+' '+check.get('output','')).lower()
        if not all(term in request for term in ['footing','bearing','settlement','pier']):return
        from workbook import ask
        prompt=check.get('output') or s.instruction
        res=await asyncio.to_thread(ask,[dict(role='system',content='Which objective does the owner request for designs meeting engineering checks? Reply COST for lowest installed cost, or RESERVE to maximize remaining capacity. One word.'),dict(role='user',content=prompt[:7000])],12)
        u=res.get('usage') or {}
        await s.usage(os.environ['MODEL_NAME'],u.get('prompt_tokens',0),u.get('completion_tokens',0),(u.get('prompt_tokens_details') or {}).get('cached_tokens',0))
        mode='RESERVE' if 'RESERVE' in res['choices'][0]['message']['content'].upper() else 'COST'
        await s.log('Comparing shallow and improved options, priority '+mode)
        body='\n'.join(Path(__file__).with_name(f+'.py').read_text().split('if __name__==')[0] for f in ['inspect_archive','bundle','bearing','footing'])
        body+='\nroot=Path(sys.argv[1]);assert not any(p.is_symlink() for p in [root,*root.parents]);foundations(root,Path(sys.argv[2]),sys.argv[3])'
        res=await s.exec(shlex.join(['python3','-c',body,str(root),str(dest),mode]),timeout_sec=350)
        if res.get('exit_code')!=0:
            await s.log('Footing analysis failed '+res.get('output','')[-240:])
            return
        data=json.loads(res['output'])
        await s.log('Reopened package and checked model exports '+json.dumps(data))
        return 'Saved '+str(dest)+' for simulation. Hold for qualified review. Preliminary sizing and approximate strength checks only. '+json.dumps(data)
    except Exception as exc:
        await s.log('Foundation study unavailable: '+type(exc).__name__)
