# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Infer explicit package requirements from the active user instruction only."""
import re
from pathlib import PurePosixPath

NAME=r'[\w][\w .+/-]{0,119}\.[a-zA-Z0-9]{1,9}'
SKIP=re.compile(r"(?i)\b(?:optional(?:ly)?|if (?:needed|applicable|available)|example|sample only|may (?:include|omit)|do not (?:include|submit)|input only|not required|when applicable|alternative format)\b")
START=re.compile(r'(?i)^#{1,4}\s+(?:deliverables?\b|(?:what|files)\b.*(?:submit|deliver|produce|return)|required (?:outputs?|files?)|submission (?:contents|requirements)|outputs?\b)')
# Normalize only plausible file tokens. Leave arbitrary prose, decimals,
# directory traversal, URLs and unrecognized extensions untouched.
_SUFFIX=r'\.(?:docx|xlsx|pptx|csv|tsv|md|pdf|dxf|ifc|json|txt|png|svg|py|xml|dwg|yaml|yml|html|xlsm|geojson)'
_TOKEN=r'(?:[\w][\w.+/-]{0,119}'+_SUFFIX+r'|[\w-]+/|'+_SUFFIX+r')'
_QUOTED=r'(?:[\w][\w .+/-]{0,119}'+_SUFFIX+r'|[\w-]+/|'+_SUFFIX+r')'
_LITERAL=re.compile(r"""(?ix)
    (?<![\w./:\x60-])
    (?:"("""+_QUOTED+r""")"|'("""+_QUOTED+r""")'|“("""+_QUOTED+r""")”|‘("""+_QUOTED+r""")’|
    \*{2}("""+_QUOTED+r""")\*{2}|("""+_TOKEN+r"""))
    (?=$|[\s,:;|)\]*]|\.(?:\s|$))
""")
def normalize(instruction):
    def render(m):
        name=m[m.lastindex]
        if '..' in name.split('/'):return m[0]
        if m[0].startswith('**'):
            number=re.match(r'\d+[.)] +',name)
            if number:return '**'+number[0]+chr(96)+name[number.end():]+chr(96)+'**'
        return chr(96)+name+chr(96)
    return _LITERAL.sub(render,instruction[:200000])

def safe(name):
    p=PurePosixPath(name)
    return (not p.is_absolute() and not any(a.startswith('.') for a in p.parts) and
            p.parts[0].lower() not in {'input','inputs','templates','source','examples'} and
            p.suffix.lower() not in ('.zip','.tar','.gz') and
            not re.search(r'(?i)(?:^|[_.-])(?:example|template|schema)(?:[_.-]|$)',p.name))

def required_members(instruction):
    """Each tuple is one required file, with alternatives where explicitly allowed."""
    if not re.search(r'(?i)\.zip\b',instruction):return []
    groups=[]
    def add(names):
        group=tuple(dict.fromkeys(names))
        if group and group not in groups and all(safe(n) for n in group):groups.append(group)
    active=False
    expand={}
    for line in instruction[:200000].splitlines():
        line=line.strip()
        if not line:continue
        if re.match(r'^#{1,2}\s',line) or re.match(r'(?i)^#{3,5}\s+(?:inputs?|sources?|examples?|references?|optional|templates?)\b',line):
            active=bool(START.search(line)) and not SKIP.search(line)
            expand={}
        package=re.search(r'(?i)\.zip\b.{0,90}?\b(?:contain(?:ing|s)?|include|with|must hold|consisting of)\b',line)
        if package and re.search(r'(?i)\b(?:input|source|reference|sample|template|provided|read|extract|unpack|open|inspect|download)\b[^\n]{0,60}\.zip\b',line[:package.start()+4]):
            package=None
        if package and not SKIP.search(line):active=True
        if not active or SKIP.search(line):continue
        if re.search(r'(?i)\b(?:for reference only|supplied input|provided input|already provided|must not (?:include|submit)|do not (?:return|modify)|is not required|omit this file)\b',line):continue
        if m:=re.search(r'\b([A-Z]) in \{([\w, -]{1,180})\}',line):
            parts=[v.strip() for v in m[2].split(',')]
            if all(re.fullmatch(r'[\w-]+',v) for v in parts):expand[m[1]]=parts
        head=re.sub(r'^(?:#{1,5}\s+)?\**(?:\d+[.)]|[-+*]|\|)\s+\**','',line)
        if m:=re.match(r'`([\w-]+/)`: *\**one +`(\.\w+)` +per\b',head,re.I):
            add([m[1]+'*'+m[2]])
        if (head!=line or package) and (m:=re.match(r'`('+NAME+r')`',head)):
            name=m[1]
            if not safe(name):continue
            if re.match(r'(?i)\s*\**\s*(?:or\b|/|, *`)',head[m.end():]):continue
            for key,values in expand.items():
                token=r'(?<![a-zA-Z0-9])'+key+r'(?![a-zA-Z0-9])'
                if re.search(token,name):
                    for v in values:add([re.sub(token,v,name)])
                    break
            else:add([name])
        if package:
            if m:=re.search(r'(?i)\bcontaining\s+`('+NAME+r')`',line):add([m[1]])
        for m in re.finditer(r'\(`('+NAME+r')`((?:,?\s*(?:or\s+)?`\.\w{1,8}`)+)\)',line):
            if 'or' in m[2]:
                add([m[1]]+[str(PurePosixPath(m[1]).with_suffix(e)) for e in re.findall(r'`(\.\w+)`',m[2])])
    return groups if len(groups)<=100 and sum(map(len,groups))<=150 else []

def package_spec(instruction):
    instruction=normalize(instruction)
    groups=required_members(instruction)
    if not groups:return {}
    allowed=re.findall(r'(?i)(?:a |one )?(?:leading|outer|enclosing) [`"]?([\w-]+/)[`"]? (?:directory |folder )?(?:inside the archive )?(?:is )?(?:allowed|accepted|tolerated)',instruction)
    result=dict(groups=groups,prefixes=allowed[:4])
    if m:=re.search(r'(?i)`([\w-]+/)`: *\**one +`\.docx` +per +Division +(\d{2}) +section',instruction):
        if (m[1]+'*.docx',) in groups:result.update(division=m[2],folder=m[1])
    return result
