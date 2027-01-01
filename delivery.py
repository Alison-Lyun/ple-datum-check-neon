# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Infer explicit output paths only from the user's live instruction."""
import re
import shlex
from pathlib import Path, PurePosixPath

PATH = re.compile(r"(?<![\w./:~-])(?:/|\./)?(?:[\w.-]+/)*(?:output|outputs|deliverables)/[\w./-]+\.[A-Za-z0-9]{1,9}(?![\w/-])")

# Detect explicit local destinations, including a simple quoted filename.
DESTINATION = re.compile(
    r"\b(?:create|save|write|produce|export|deliver|submit|generate|return|output|store|place)"
    r"(?:\s+(?:a|an|the|file|report|named|called|to|as|at|in|into|under|this|new|result|script|archive|document|output)){0,7}"
    r"\s+[`'\"]((?:/|\./)?(?:[\w.-]+/)*[\w.-]+\.[A-Za-z0-9]{1,9})[`'\"]",re.I)

def explicit_references(prompt):
    """Do not spend a repair session on an optional file or a script default."""
    for match in DESTINATION.finditer(prompt):
        if not PATH.fullmatch(match[1]):yield match[1]
    for match in PATH.finditer(prompt):
        prefix=prompt[max(0,match.start()-130):match.start()]
        if re.search(r"(?:\bdefault(?:s to)?|\boptional(?:ly)?|\byou may (?:also )?(?:write|save|include|produce))\s*[:=]?\s*[`'\"]?$",prefix,re.I):
            continue
        if re.search(r"\boptional(?: side)? (?:file|output|deliverable|attachment)\)?[ *]*\n[^\n]{0,90}$",prefix,re.I) and not re.search(r"\b(?:must|required|mandatory)\b",prefix.split('\n')[-1],re.I):
            continue
        yield match.group()

def targets(prompt):
    result=[]
    for raw in explicit_references(prompt):
        p=PurePosixPath(raw)
        if (p.is_absolute() and not raw.startswith('/app/')) or '..' in p.parts or p in result or len(str(p))>512:
            continue
        result.append(p)
    return [str(p) for p in result[:8] if p.is_absolute() or not any(
        q.is_absolute() and q.parts[-len(p.parts):]==p.parts for q in result)]

def check_command(path,instruction=""):
    quoted=shlex.quote(path)
    cmd=f"test -f {quoted} && test -s {quoted} && ! test -L {quoted}"
    if PurePosixPath(path).suffix.lower() in (".zip",".docx",".xlsx",".pptx",".pdf",".dxf",".ifc",".json"):
        code=Path(__file__).with_name("inspect_archive.py").read_text()
        cmd+=" && python3 -c "+shlex.quote(code)+" "+quoted
        if path.lower().endswith('.zip') and instruction:
            import json
            from requirements_zip import package_spec
            spec=package_spec(instruction)
            if spec:cmd+=' '+shlex.quote(json.dumps(spec,ensure_ascii=False))
    elif path.endswith(".py"):
        cmd+=" && python3 -c "+shlex.quote("import ast,sys; assert ast.parse(open(sys.argv[1],'rb').read()).body")+" "+quoted
    return cmd

async def missing(session,paths):
    bad=[]
    for p in paths:
        r=await session.exec(check_command(p),timeout_sec=15)
        if r.get('exit_code')!=0 or r.get('timed_out'):
            bad.append(p)
    return bad

def local_outputs(prompt):
    """Only explicit /filesystem destinations, never a cloud folder or input mention."""
    names=[]
    for m in re.finditer(r"(?i)\b(?:save(?:d)?|write|export|produce|store|deliver)\s+(?:(?:it|this|the|a|final|completed|finished|report|record|memo|result|output|document|file|workbook)\s+){0,5}(?:as|to|at|in)\s+[`'\"]?(/filesystem/(?:[\w.-]+/)*[\w.-]+\.(?:docx|xlsx|pdf|pptx|ifc|json|zip|dxf))(?=[\s'\",;:)`]|\.(?:\s|$)|$)",prompt):
        p=PurePosixPath(m[1])
        if not m[1].startswith('/filesystem/') or any(v.startswith('.') for v in p.parts) or len(m[1])>512:continue
        # Do not turn optional or prohibited work into instructions to act.
        prefix=re.split(r'[.!?\n]',prompt[max(0,m.start()-160):m.start()])[-1]
        if re.search(r"(?i)\b(?:not|never|may|optional(?:ly)?|if|don't|avoid|instead of|no need to|can)\b",prefix):continue
        if str(p) not in names:names.append(str(p))
    return names[:8]

# The local audit uses a literal path only. Never infer a destination from a
# model guess, a title, an input example, or a service filing instruction.
_RELATIVE = re.compile(
    r"\b(?:save(?:d)?|write|export|produce|deliver|return)"
    r"(?:[ \t]+(?:it|your|work|the|a|an|as|single|word|finished|final|completed|new|document|memo|report|record|file|workbook|pdf)){0,8}"
    r"[ \t]+(?:as|named|called|to)[ \t]+[`'\"]?"
    r"((?:[\w][\w.-]*/)*[\w][\w.-]*\.(?:docx|xlsx|pptx|pdf|ifc|dxf|json|zip))"
    r"(?=[`'\"),;:]|\.(?:\s|$)|[ \t]*(?:\n|$))", re.I)

def relative_outputs(prompt):
    """A single explicit, unambiguous project-relative file for local inspection."""
    if re.search(r"(?i)\b(?:remote|cloud|upload|document store|shared drive|nextcloud|sharepoint)\b",prompt):return []
    matches=[]
    for m in _RELATIVE.finditer(prompt):
        name=m[1]
        if len(name)>360 or '..' in name or name.count('/')>8:continue
        start=max(prompt.rfind('\n',0,m.start()),prompt.rfind('. ',0,m.start()))
        prefix=prompt[start+1:m.start()]
        if re.search(r"(?i)\b(?:not|never|no|can|may|might|if|unless|optional(?:ly)?|avoid|instead|example|sample|default|should|could|don't|mustn't|without|previously|was|already|input|existing)\b",prefix):continue
        if re.search(r"(?i)\b(?:template|example|sample|input|original|archive copy)\b",name.replace('_',' ')):continue
        tail=prompt[m.end():].split('\n')[0].split('. ')[0]
        if re.search(r"(?i)\b(?:remote|cloud|upload|filed in|document store|attachment|shared drive|if|unless|optional(?:ly)?)\b",tail):continue
        if re.match(r"""(?i)^[`'",) ]*(?:or|and|instead|only if)\b""",tail):continue
        if re.search(r"(?i)\b(?:e\.g\.|for instance|for example|previously|optional|do not|never)[: \t-]*\n?\s*$",prompt[:m.start()]):continue
        matches.append(name)
    return list(set(matches)) if len(set(matches))==1 else []
