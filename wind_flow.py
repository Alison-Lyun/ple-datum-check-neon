# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Compare facade and diaphragm options with wind patches and lateral schedules."""
import asyncio,os,shlex,json,re
from pathlib import Path,PurePosixPath

async def wind_study(s,paths):
    if len(paths)!=1 or not paths[0].endswith('.zip'):return
    dest=PurePosixPath(paths[0])
    if dest.is_absolute() or '..' in dest.parts or dest.parent.name!='output':return
    root=dest.parent.parent
    try:
        # Discover data contracts in the workspace without relying on a project identifier.
        names=['task.md']
        check=await s.exec(' && '.join(['test ! -e '+shlex.quote(str(dest))]+['test -f '+shlex.quote(str(root/name)) for name in names]+
              ['cat '+shlex.join([str(root/name) for name in names[:1]])]),timeout_sec=15)
        if check.get('exit_code')!=0:return
        brief=check.get('output','').lower()
        if not all(w in brief for w in ('diaphragm','deck','chord','collector')):return
        seismic=all(w in brief for w in ('seismic','precast','anchorage'))
        if not seismic and not all(w in brief for w in ('wind','pier','stiffness')):return
        from workbook import ask
        prompt=check.get('output') or s.instruction
        res=await asyncio.to_thread(ask,[dict(role='system',content='Which objective does the owner request for designs meeting engineering checks? Reply COST for lowest installed cost, or RESERVE to maximize remaining capacity. One word.'),dict(role='user',content=prompt[:7000])],12)
        u=res.get('usage') or {}
        await s.usage(os.environ['MODEL_NAME'],u.get('prompt_tokens',0),u.get('completion_tokens',0),(u.get('prompt_tokens_details') or {}).get('cached_tokens',0))
        mode='RESERVE' if 'RESERVE' in res['choices'][0]['message']['content'].upper() else 'COST'
        if seismic:
            await s.log('Checking precast wall coupling and inertial load distributions, priority '+mode)
            body='\n'.join(Path(__file__).with_name(f+'.py').read_text().split('if __name__==')[0] for f in ['inspect_archive','bundle','membrane','panels','seismic'])
            body+='\nroot=Path(sys.argv[1]);assert not any(p.is_symlink() for p in [root,*root.parents]);lateral(root,Path(sys.argv[2]),sys.argv[3])'
            run=await s.exec(shlex.join(['python3','-c',body,str(root),str(dest),mode]),timeout_sec=360)
            if run.get('exit_code')!=0:
                await s.log('Inertia study unavailable: '+run.get('output','')[-340:])
                return
            metrics=json.loads(run['output'])
            return 'Saved '+str(dest)+' for simulation. Approximate panel widths and steel capacities. Hold for engineering review. '+json.dumps(metrics)
        await s.log('Checking membrane and facade load paths, priority '+mode)
        body='\n'.join(Path(__file__).with_name(f+'.py').read_text().split('if __name__==')[0] for f in ['inspect_archive','bundle','membrane','facade'])
        body+='\nroot=Path(sys.argv[1]);assert not any(p.is_symlink() for p in [root,*root.parents]);study(root,Path(sys.argv[2]),sys.argv[3])'
        res=await s.exec(shlex.join(['python3','-c',body,str(root),str(dest),mode]),timeout_sec=350)
        if res.get('exit_code')!=0:
            await s.log('Load path study failed '+res.get('output','')[-240:])
            return
        data=json.loads(res['output'])
        await s.log('Reopened package and checked model exports '+json.dumps(data))
        return 'Saved '+str(dest)+' for simulation. Hold for qualified review. Check connection capacity, drift and mesh sensitivity before relying on the model. '+json.dumps(data)
    except Exception as exc:
        await s.log('Lateral analysis unavailable: '+type(exc).__name__)
