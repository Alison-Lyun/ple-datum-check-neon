# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Check ZIP data without extraction, network access, or executing any contents."""
import csv,io,json,stat,sys,zipfile
from pathlib import PurePosixPath

import math,re

def table_issues(sheet):
    """Advisory checks on numeric relationships. No formula execution."""
    # Only literal values with an unambiguous header. Never assume a blank is zero.
    equations=[
        ('totalusd',('quantity','unitcostusd'),math.prod),
        ('totalkw',('chillerkw','fankw','pumpkw'),sum),
        ('cwrf',('cwsf','rangef'),sum),
        ('demandanchorkips',('fpplf','spacingft'),lambda x:math.prod(x)/1000),
        ('totalprojectcostusd',('routelengthft','costperlfusd'),math.prod),
    ]
    rows=iter(sheet.iterfind('{*}sheetData/{*}row'))
    header=next(rows,None)
    if header is None:return
    def col(cell):return cell.get('r','').rstrip('0123456789')
    names={}
    for cell in header.findall('{*}c'):
        if cell.get('t')!='inlineStr':continue
        label=''.join(x.text or '' for x in cell.iterfind('.//{*}t'))
        key=re.sub('[^a-z0-9]','',label.lower())
        names[key]=col(cell) if key not in names else None
    rules=[(out,[names[k] for k in (out,*args)],op) for out,args,op in equations if all(names.get(k) for k in (out,*args))]
    if not rules:return
    for row in rows:
        values={}
        for cell in row.findall('{*}c'):
            if cell.get('t','n')!='n' or cell.find('{*}f') is not None:continue
            try:v=float(cell.findtext('{*}v'))
            except (ValueError,TypeError):continue
            if math.isfinite(v):values[col(cell)]=v
        for out,columns,op in rules:
            if all(k in values for k in columns):
                actual,*terms=[values[k] for k in columns]
                expected=op(terms)
                yield out,columns[0]+row.get('r',''),actual,expected,math.isclose(actual,expected,abs_tol=.05,rel_tol=.005)

def check_part(name,body):
    """Read structural markers, never evaluate expressions or follow linked resources."""
    import ast, posixpath, re
    from xml.etree import ElementTree as xml
    from urllib.parse import unquote
    ext=PurePosixPath(name).suffix.lower()
    if not body:raise ValueError('empty file')
    if ext in ('.docx','.xlsx','.pptx'):
        root,kind={'.docx':('word/document.xml','document'),'.xlsx':('xl/workbook.xml','workbook'),'.pptx':('ppt/presentation.xml','presentation')}[ext]
        with zipfile.ZipFile(io.BytesIO(body)) as package:
            members=package.infolist()
            if len(members)>5000 or sum(i.file_size for i in members)>64*1024**2:
                raise OverflowError('office package exceeds inspection budget')
            if len(set(package.namelist()))!=len(members):raise ValueError('duplicate package member')
            tags={}
            for part in members:
                if part.is_dir():continue
                data=package.read(part)
                if not part.filename.endswith(('.xml','.rels')):continue
                if re.search(br'<!DOCTYPE',data,re.I):raise OverflowError('unsupported document type declaration')
                tree=xml.fromstring(data)
                tags[part.filename]=tree.tag.split('}')[-1]
                if ext=='.xlsx' and tags[part.filename]=='worksheet':
                    mismatches=[(key,cell) for key,cell,_,_,ok in table_issues(tree) if not ok]
                    if mismatches:
                        # Some reviews intentionally record conflicting values. Warn, never auto-correct.
                        print('Review worksheet arithmetic',len(mismatches),[(k,c[:16]) for k,c in mismatches[:3] if re.fullmatch(r'[A-Z]+[0-9]+',c)])
                if part.filename==root and ext=='.docx':
                    block=tree.find('{*}body')
                    if block is None or not any(e.tag.split('}')[-1] in ('drawing','pict','object','altChunk') or
                            (e.tag.split('}')[-1] in ('t','instrText') and (e.text or '').strip()) for e in block.iter()):
                        raise ValueError('word document has no visible content')
                if part.filename.endswith('.rels'):
                    base=posixpath.dirname(posixpath.dirname(part.filename))
                    for link in tree:
                        if link.get('TargetMode')=='External':continue
                        target=link.get('Target','').split('#',1)[0]
                        if not target:continue
                        path=posixpath.normpath(posixpath.join(base,target)).lstrip('/')
                        if path not in package.NameToInfo and unquote(path) not in package.NameToInfo:
                            raise ValueError('missing internal office relationship target')
            if tags.get(root)!=kind or tags.get('[Content_Types].xml')!='Types' or tags.get('_rels/.rels')!='Relationships':
                raise ValueError('incomplete office package')
    elif ext=='.ifc':
        if not body.lstrip().startswith(b'ISO-10303-21;') or b'END-ISO-10303-21;' not in body[-2048:]:
            raise ValueError('incomplete IFC STEP exchange')
    elif ext=='.dxf' and not body.startswith(b'AutoCAD Binary DXF'):
        if not re.search(br'(?:^|\n)\s*0\s*\n\s*EOF\s*$',body[-1024:]):raise ValueError('missing DXF end record')
    elif ext=='.pdf':
        if b'%PDF-' not in body[:1024] or b'%%EOF' not in body[-4096:]:raise ValueError('incomplete PDF')
    elif ext=='.py':
        if not ast.parse(body).body:raise ValueError('empty script')
    elif ext=='.json':json.loads(body)
    elif ext=='.csv':
        rows=csv.reader(io.StringIO(body.decode('utf-8-sig')),strict=True)
        first=next(rows,[])
        if not first or any(row and len(row)!=len(first) for row in rows):raise ValueError('inconsistent CSV columns')
    elif ext in ('.md','.txt') and not body.strip():raise ValueError('blank text')

def validate(archive):
    seen=set()
    count=0
    with zipfile.ZipFile(archive) as z:
        if len(z.infolist())>5000 or sum(i.file_size for i in z.infolist())>64*1024**2:
            raise OverflowError('oversized archive')
        for info in z.infolist():
            name=info.filename.replace('\\','/')
            p=PurePosixPath(name)
            if p.is_absolute() or '..' in p.parts or stat.S_ISLNK(info.external_attr>>16):
                raise ValueError('unsafe path')
            key=str(p).casefold()
            if key in seen:raise ValueError('duplicate path')
            seen.add(key)
            if info.is_dir():continue
            body=z.read(info)
            if not body:raise ValueError('empty member')
            count+=1
            try:check_part(name,body)
            except (OverflowError,UnicodeDecodeError):raise
            except Exception as exc:raise ValueError(f'{name!r}: {exc}') from exc
    if count==0:raise ValueError('empty archive')
    return count

if __name__=='__main__':
    from pathlib import Path
    path=Path(sys.argv[1])
    try:
        if any(x.is_symlink() for x in [path,*path.parents]):raise ValueError('linked output')
        if path.suffix.lower()=='.zip':print('Checked ZIP members',validate(path))
        elif path.stat().st_size>95*1024**2:raise OverflowError()
        else:check_part(path.name,path.read_bytes())
    except (OverflowError,UnicodeDecodeError):sys.exit(125)
