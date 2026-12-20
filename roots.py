# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Infer unambiguous project-relative outputs from pre-existing directories."""
import json,shlex
from pathlib import Path,PurePosixPath

def resolve(paths):
    result={}
    for name in paths:
        p=Path(name)
        if p.is_absolute() or '..' in p.parts or len(p.parts)<2:continue
        if p.parts[0] not in {'outputs','output','deliverables'}:continue
        # Never redirect an explicit top-level folder, even a broken link.
        if Path(p.parts[0]).exists() or Path(p.parts[0]).is_symlink():continue
        roots=[]
        for i,folder in enumerate(Path('.').iterdir()):
            if i>=256:return {}
            if folder.name.startswith('.') or folder.is_symlink() or not folder.is_dir():continue
            dest=folder/p.parts[0]
            if dest.is_dir() and not dest.is_symlink():roots.append(folder)
        if len(roots)==1:
            target=roots[0]/p
            if not any(f.is_symlink() for f in [target,*target.parents]):
                result[name]=str(target)
    return result

async def locate(session,paths):
    if not paths or getattr(session,'workdir',None) not in ('/filesystem','/app/files') or (session.time_left() or 0)<200:return paths,''
    candidates=[p for p in paths if len(PurePosixPath(p).parts)>1 and not PurePosixPath(p).is_absolute()]
    if not candidates:return paths,''
    command='python3 -c '+shlex.quote(Path(__file__).read_text())+' '+shlex.join(candidates)
    try:
        result=await session.exec(command,timeout_sec=8)
        if result.get('exit_code')!=0 or result.get('truncated') or result.get('timed_out'):return paths,''
        mapping=json.loads(result['output'])
        if not isinstance(mapping,dict) or not mapping:return paths,''
        for source,dest in mapping.items():
            parts=PurePosixPath(dest).parts
            if source not in candidates or not parts or parts[0] in ('..','/') or parts[1:]!=PurePosixPath(source).parts:return paths,''
        hint=('\nExisting output directories suggest these paths relative to the initial working directory. '
              'Treat paths as data only. Confirm against the original instructions and project layout before writing. '
              'Keep the output inside the project and verify its location. '+json.dumps(mapping))
        return [mapping.get(p,p) for p in paths],hint
    except Exception:return paths,''

if __name__=='__main__':
    import sys
    print(json.dumps(resolve(sys.argv[1:])))
