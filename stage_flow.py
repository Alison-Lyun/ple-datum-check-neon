# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Schedule lifts when both issued logic and a temporary works procedure exist."""
import asyncio,os,shlex,json,re
from pathlib import Path,PurePosixPath

async def programme(s,paths):
    if len(paths)!=1 or not paths[0].endswith('.zip'):return
    dest=PurePosixPath(paths[0])
    if dest.is_absolute() or '..' in dest.parts or dest.parent.name!='output':return
    root=dest.parent.parent
    try:
        names=['task.md','handover/instruction_to_engineer.md','programme/activity_list.csv',
               'programme/zone_work_schedule.csv','catalogue/shoring_grid_options.csv']
        check=await s.exec(' && '.join(['test ! -e '+shlex.quote(str(dest))]+['test -f '+shlex.quote(str(root/name)) for name in names]+
              ['cat '+shlex.join([str(root/name) for name in names[:2]])]),timeout_sec=15)
        if check.get('exit_code')!=0:return
        from workbook import ask
        prompt=check.get('output') or s.instruction
        res=await asyncio.to_thread(ask,[dict(role='system',content='Choose a priority for a resource constrained search. Reply YARD to emphasize large-area stock constraints or CRANE for more diversified starts to spread lifts. One word.'),dict(role='user',content=prompt[:7000])],12)
        u=res.get('usage') or {}
        await s.usage(os.environ['MODEL_NAME'],u.get('prompt_tokens',0),u.get('completion_tokens',0),(u.get('prompt_tokens_details') or {}).get('cached_tokens',0))
        mode='CRANE' if 'CRANE' in res['choices'][0]['message']['content'].upper() else 'YARD'
        await s.log('Scheduling issued activities with daily resource limits, priority '+mode)
        body='\n'.join(Path(__file__).with_name(f+'.py').read_text().split('if __name__==')[0] for f in ['inspect_archive','bundle','stages'])
        body+='\nroot=Path(sys.argv[1]);assert not any(p.is_symlink() for p in [root,*root.parents]);plan(root,Path(sys.argv[2]),sys.argv[3])'
        res=await s.exec(shlex.join(['python3','-c',body,str(root),str(dest),mode]),timeout_sec=350)
        if res.get('exit_code')!=0:
            await s.log('Programme check failed '+res.get('output','')[-240:])
            return
        data=json.loads(res['output'])
        await s.log('Reopened package and checked daily allocations '+json.dumps(data))
        return 'Saved '+str(dest)+' for simulation. Qualified review required. '+json.dumps(data)
    except Exception as exc:
        await s.log('Scheduling unavailable: '+type(exc).__name__)
