# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Check ZIP data without extraction, network access, or executing any contents."""
import csv,io,json,stat,sys,zipfile
from pathlib import PurePosixPath

import math,re

def table_issues(sheet,shared=()):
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
    def col(cell):return cell.get('r','').rstrip('0123456789')
    # Ignore title rows. Do not infer units from values or accept duplicate headings.
    for header in itertools.islice(rows,12):
        names={}
        for cell in header.findall('{*}c'):
            if cell.find('{*}f') is not None:continue
            if cell.get('t')=='inlineStr':
                label=''.join(x.text or '' for x in cell.iterfind('.//{*}t'))
            elif cell.get('t')=='s':
                index=cell.findtext('{*}v','')
                if not re.fullmatch('[0-9]{1,7}',index) or int(index)>=len(shared):continue
                label=shared[int(index)]
            else:continue
            key=re.sub('[^a-z0-9]','',label.lower())
            names[key]=col(cell) if key not in names else None
        rules=[(out,[names[k] for k in (out,*args)],op) for out,args,op in equations if all(names.get(k) for k in (out,*args))]
        if rules:break
    else:return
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

import itertools

def relation_alerts(rows,triples=True):
    """Check ratios and repeated sums/products on literal cells, ignoring labels."""
    columns={}
    for r,values in itertools.islice(rows,800):
        for c,v in itertools.islice(values.items(),32):
            if math.isfinite(v) and 1e-9<abs(v)<1e12:
                columns.setdefault(c,{})[r]=v
    cols=[k for k,d in columns.items() if len(d)>=12 and len(set(d.values()))>=5][:20]
    def inspect(x,y,z,op):
        a,b=columns[x],columns[y]
        c=columns[z] if z else None
        count=0
        # At most one exceptional row. The median of three is robust to it.
        ratio=1.
        common=[]
        for i,v in a.items():
            if i not in b or (c is not None and i not in c):continue
            if op=='+':estimate=v+b[i]
            elif op=='*':estimate=v*b[i]
            else:estimate=v
            actual=c[i] if c is not None else b[i]
            if abs(estimate)<1e-10:continue
            pair=(i,actual,estimate)
            common.append(pair)
            if len(common)==3:
                if op!='+':ratio=sorted(t/u for _,t,u in common)[1]
                if abs(ratio)<1e-9 or abs(ratio)>1e9:return
                if sum(not math.isclose(t,u*ratio,rel_tol=.0005,abs_tol=.00001) for _,t,u in common)>1:return
            elif len(common)>=4:
                if not math.isclose(actual,estimate*ratio,rel_tol=.0005,abs_tol=.00001):
                    count+=1
                    if count>1:return
        if len(common)<12:return
        bad=[(i,v,w*ratio) for i,v,w in common if not math.isclose(v,w*ratio,rel_tol=.0005,abs_tol=.00001)]
        if len(bad)!=1:return
        i,v,w=bad[0]
        if not (.09<=v/w<=.11 or 9<=v/w<=11):return
        for d in (a,b,c):
            if d is not None and len({d[j] for j,_,_ in common if j!=i})<5:return
        return (i,x,op,y,z,round(ratio,9),len(common))
    for x,y in itertools.combinations(cols,2):
        hit=inspect(x,y,None,'~')
        if hit:yield hit
        if not triples:continue
        for z in cols:
            if z in (x,y):continue
            for op in ('+','*'):
                hit=inspect(x,y,z,op)
                if hit:yield hit

def literal_rows(tree,labels=None):
    for row in itertools.islice(tree.iterfind('{*}sheetData/{*}row'),1,801):
        r=row.get('r','')
        if not re.fullmatch('[0-9]{1,7}',r):continue
        found={}
        for cell in itertools.islice(row.iterfind('{*}c'),64):
            ref=cell.get('r','')
            if cell.find('{*}f') is not None:continue
            if cell.get('t','n')!='n':
                if labels is not None and cell.get('t') in ('s','inlineStr'):
                    label=''.join(cell.itertext())[:80]
                    if label:labels.setdefault(ref.rstrip('0123456789'),{})[int(r)]=label
                continue
            if not re.fullmatch('[A-Z]{1,3}'+r,ref):continue
            try:found[ref[:-len(r)]]=float(cell.findtext('{*}v'))
            except (TypeError,ValueError):pass
        yield int(r),found

def csv_rows(rows,labels=None):
    for i,row in enumerate(itertools.islice(rows,800),2):
        d={}
        for j,field in enumerate(row[:32],1):
            try:d[j]=float(field)
            except (ValueError,TypeError):
                if labels is not None and field:labels.setdefault(j,{})[i]=field[:80]
        yield i,d
def scale_alerts(rows):
    """Single decimal-scale break in an otherwise compact numeric series."""
    vals={}
    for i,row in rows:
        for k,x in row.items():
            if math.isfinite(x):vals.setdefault(k,[]).append((abs(x),i))
    for k,samples in vals.items():
        if len(samples)<12:continue
        samples.sort()
        for seq,mult in [(samples,10),(samples[::-1],.1)]:
            x,i=seq[-1]
            lo,hi=sorted((seq[0][0],seq[-2][0]))
            if lo<=0 or hi>2.5*lo or not lo*.98<=x/mult<=hi*1.02:continue
            # Duplicates with a single absolute value may be case labels.
            if len({v for v,_ in seq[:-1]})<4:continue
            yield i,k,mult,len(seq)

def review_series(rows,labels):
    # One-off material categories can legitimately have very different rates.
    from collections import Counter
    rare=set()
    for column in labels.values():
        counts=Counter(column.values())
        if 2<=len(counts)<=len(column)//3:
            rare.update(i for i,v in column.items() if counts[v]==1)
    for i,x,op,y,z,scale,n in relation_alerts(iter(rows)):
        if i not in rare:yield i,(x,y,z) if z else (x,y),'row relation',n
    for i,k,_,n in scale_alerts(rows):
        if i not in rare:yield i,(k,),'scale',n

def advise_series(name,rows,labels):
    # Heuristics never invalidate the package or request an automatic edit.
    for i,cols,kind,n in itertools.islice(review_series(rows,labels),2):
        safe=re.sub('[^a-zA-Z0-9./_-]','_',name)[-75:]
        print('Review numeric series',safe,'row',i,'columns',','.join(map(str,cols)),kind,'among',n)

def warn_totals(name,issues):
    safe=re.sub('[^a-zA-Z0-9./_-]','_',name)[-85:]
    hits=0
    for key,cell,actual,expected,ok in issues:
        if ok or not math.isfinite(expected) or not re.fullmatch('[A-Z]{1,3}[0-9]{1,7}',cell):continue
        # Contradictions in a review can be intentional. Never rewrite a cell here.
        print('Review worksheet arithmetic',safe,cell,key,format(actual,'.9g'),format(expected,'.9g'))
        hits+=1
        if hits==3:break

def reference_outliers(sheet,edges=True):
    """Compare simple arithmetic with four peers. Never evaluate or rewrite formulas."""
    address=re.compile(r'([A-Z]{1,3})([1-9][0-9]{0,6})')
    token=re.compile(r"(?:[A-Z_][A-Z_0-9.]*!)?[$]?[A-Z]{1,3}[$]?([1-9][0-9]{0,6})(?![A-Z0-9_(])|SUM[(]|[0-9]+(?:[.][0-9]+)?|[():,+*/%-]")
    grid={}
    for c in sheet.iterfind('.//{*}c'):
        f=c.find('{*}f')
        if f is None or f.attrib or not f.text or len(f.text)>256:continue
        pos=address.fullmatch(c.get('r',''))
        if not pos:continue
        coord=pos[1],int(pos[2])
        if len(grid)>=12000 or coord in grid:return
        # Exclude strings, external references, named ranges and complex formulas.
        text=f.text.upper()
        i=0
        shape=[]
        refs=[]
        while i<len(text):
            t=token.match(text,i)
            if not t:break
            i=t.end()
            if t[1]:
                shape.append(t[0][:-len(t[1])]+'#')
                refs.append(int(t[1]))
            else:shape.append(t[0])
        if i==len(text) and refs:grid[coord]=(tuple(shape),refs)
    for (col,r),(shape,refs) in grid.items():
        offsets=(-2,-1,1,2)
        def peers_at(steps):
            return [grid.get((col,r+i)) for i in steps]
        peers=peers_at(offsets)
        if any(p is None for p in peers) and edges:
            # Require six contiguous peers near a boundary. Do not jump a
            # subtotal, a change in formula structure, or a blank row.
            left=next((n for n in range(6) if (col,r-n-1) not in grid),6)
            offsets=(*range(-left,0),*range(1,7-left))
            peers=peers_at(offsets)
        if any(not p or p[0]!=shape for p in peers):continue
        errors=[]
        for j,values in enumerate(zip(*(p[1] for p in peers))):
            if len(set(values))==1:expected=values[0]
            elif len({v-d for v,d in zip(values,offsets)})==1:expected=values[0]-offsets[0]
            else:break
            if expected<1:break
            if refs[j]!=expected:errors.append((j+1,refs[j],expected))
        else:
            if len(errors)==1:yield col+str(r),*errors[0]

def advise_links(name,sheet):
    safe=re.sub('[^a-zA-Z0-9./_-]','_',name)[-75:]
    for cell,k,actual,expected in itertools.islice(reference_outliers(sheet),3):
        print('Review formula row',safe,cell,k,actual,expected)

def formula_candidate(sheet,cell,titles):
    """Infer a review hint only for two matching adjacent quantity × rate formulas."""
    loc=re.fullmatch(r'([A-Z]{1,3})([1-9][0-9]{0,6})',cell.get('r',''))
    if not loc:return ''
    col,row=loc[1],int(loc[2])
    wanted={col+str(row+d) for d in (-1,1)}
    nearby={c.get('r'):c.findtext('{*}f') for c in sheet.iterfind('.//{*}c') if c.get('r') in wanted}
    forms=[]
    for n in (row-1,row+1):
        f=nearby.get(col+str(n)) or ''
        match=re.fullmatch(r"([A-Z]{1,3})([0-9]+)\*('[A-Za-z0-9 _.-]+'|[A-Za-z_][A-Za-z0-9_.]*)!([A-Z]{1,3})([0-9]+)",f)
        if not match or match[1]==col or match[2]!=str(n) or match[5]!=str(n):return ''
        if match[3].strip("'").casefold() not in titles:return ''
        forms.append(f'{col}{row}={match[1]}{row}*{match[3]}!{match[4]}{row}')
    if forms[0]!=forms[1]:return ''
    return '; adjacent rows suggest '+forms[0]+'. Verify source and units before using.'

def check_formulas(sheet,part,titles):
    """Reject broken direct references. Never follow a workbook or execute formulas."""
    for cell in sheet.iterfind('.//{*}c'):
        formula=cell.find('{*}f')
        if formula is None:continue
        where=part+' '+cell.get('r','?')[:12]
        if cell.get('t')=='e' and cell.findtext('{*}v') in ('#REF!','#DIV/0!','#NAME?','#NUM!','#VALUE!','#NULL!'):
            raise ValueError(where+' cached formula error; verify source and recalculate')
        expr=formula.text or ''
        if '!' not in expr:continue
        # Skip external workbooks, structured references and 3-D ranges.
        if '[' in expr or ']' in expr or len(expr)>8192:continue
        # Excel strings and apostrophe-delimited identifiers use doubled quotes.
        tokens=re.finditer(r"""(?:"(?:[^"]|"")*"|'(?:[^']|'')*'|#(?:REF|DIV/0|NULL|VALUE|NUM|SPILL|CALC|FIELD|BLOCKED|UNKNOWN|CONNECT|BUSY)!|[\w.]+|.)""",expr,re.S|re.I)
        prev=''
        for m in tokens:
            token=m[0]
            if token.upper()=='#REF!':
                raise ValueError(where+' broken #REF! in formula; verify source cells'+formula_candidate(sheet,cell,titles))
            if token=='!' and prev and titles:
                if prev.startswith("'"):title=prev[1:-1].replace("''","'")
                elif re.fullmatch(r'[\w.]+',prev):title=prev
                else:continue
                if ':' in expr[:m.start()] or ':' in title:continue
                if title.casefold() not in titles:
                    raise ValueError(where+' formula names an absent sheet; verify workbook tabs'+formula_candidate(sheet,cell,titles))
            prev=token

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
            shared=[]
            titles=set()
            if ext=='.xlsx' and root in package.NameToInfo:
                raw=package.read(root)
                if re.search(br'<!DOCTYPE',raw,re.I):raise OverflowError('unsupported document type declaration')
                titles={s.get('name','').casefold() for s in xml.fromstring(raw).iterfind('{*}sheets/{*}sheet')}
            if ext=='.xlsx' and 'xl/sharedStrings.xml' in package.namelist():
                raw=package.read('xl/sharedStrings.xml')
                if re.search(br'<!DOCTYPE',raw,re.I):raise OverflowError('unsupported document type declaration')
                shared=[''.join(t.text or '' for t in si.iterfind('.//{*}t')) for si in xml.fromstring(raw).iterfind('{*}si')]
            for part in members:
                if part.is_dir():continue
                data=package.read(part)
                if not part.filename.endswith(('.xml','.rels')):continue
                if re.search(br'<!DOCTYPE',data,re.I):raise OverflowError('unsupported document type declaration')
                tree=xml.fromstring(data)
                tags[part.filename]=tree.tag.split('}')[-1]
                if ext=='.xlsx' and tags[part.filename]=='worksheet':
                    check_formulas(tree,part.filename,titles)
                    advise_links(name+'/'+part.filename,tree)
                    labels={}
                    advise_series(name+'/'+part.filename,list(literal_rows(tree,labels)),labels)
                    warn_totals(name+'/'+part.filename,table_issues(tree,shared))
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
        sample=list(itertools.islice(rows,800))
        if not first or any(row and len(row)!=len(first) for row in itertools.chain(sample,rows)):raise ValueError('inconsistent CSV columns')
        labels={}
        advise_series(name,list(csv_rows(sample,labels)),labels)
    elif ext in ('.md','.txt') and not body.strip():raise ValueError('blank text')

def omitted(names,spec):
    # A requirement may offer multiple formats. A directory pattern only proves presence.
    files={str(PurePosixPath(n)) for n in names if not n.endswith('/')}
    def present(name,folder):
        if '/*.' in name:
            parent,suffix=name.split('*',1)
            return any(n.startswith(folder+parent) and n.endswith(suffix) and '/' not in n[len(folder+parent):] for n in files)
        return folder+name in files
    def missing(folder):
        return [' or '.join(g) for g in spec['groups'] if not any(present(n,folder) for n in g)]
    return min((missing(prefix) for prefix in ['',*spec.get('prefixes',[])]),key=len)

def external_sections(project,spec):
    """Use only a unique local scope document with an explicit exclusive list."""
    from pathlib import Path
    from xml.etree import ElementTree as xml
    if not spec or not spec.get('division') or not project:return []
    root=Path(project)
    if any(p.is_symlink() for p in (root,*root.parents)):return []
    try:
        candidates=[]
        # Do not walk the workspace or look outside the contract directory.
        for i,parent in enumerate(root.iterdir()):
            if i>256:return []
            if parent.is_symlink() or not re.fullmatch(r'(?:\d+[-_ ])?(?:contract|scope|contracts|procurement)',parent.name,re.I) or not parent.is_dir():continue
            for j,child in enumerate(parent.iterdir()):
                if j>256:return []
                if not child.is_symlink() and re.fullmatch(r'(?:SOW|scope[-_ ]of[-_ ]work).*\.docx',child.name,re.I) and child.is_file():
                    candidates.append(child)
        if len(candidates)!=1:return []
        with zipfile.ZipFile(candidates[0]) as doc:
            if doc.getinfo('word/document.xml').file_size>4_000_000:return []
            raw=doc.read('word/document.xml')
        if b'<!DOCTYPE' in raw.upper():return []
        ids=[]
        for para in xml.fromstring(raw).iterfind('.//{*}p'):
            line=''.join(t.text or '' for t in para.iterfind('.//{*}t'))
            m=re.search(r'(?i)\bonly deliver,?\s+(?:the )?following sections\s*:\s*([^.!?]+)',line)
            if not m:continue
            for piece in m[1].split(';'):
                hit=re.match(r'\s*(\d{2}\s+\d{2}\s+\d{2})\s+',piece)
                if not hit:return []
                ids.append(' '.join(hit[1].split()))
        if not (0<len(ids)<=100 and len(ids)==len(set(ids)) and all(k[:2]==spec['division'] for k in ids)):return []
        return ids
    except (OSError,KeyError,RuntimeError,zipfile.BadZipFile,xml.ParseError):
        return []

def section_title(data):
    from xml.etree import ElementTree as xml
    with zipfile.ZipFile(io.BytesIO(data)) as doc:
        tree=xml.fromstring(doc.read('word/document.xml'))
    title=' '.join((v.text or '') for _,v in zip(range(32),tree.iterfind('.//{*}t')))[:512]
    m=re.search(r'(?i)\bSECTION\s+(\d{2}[ .-]+\d{2}[ .-]+\d{2})\b',title)
    return ' '.join(re.split('[ .-]+',m[1])) if m else None

def validate(archive,spec=None,project=None):
    required=external_sections(project,spec)
    titles=[]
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
            try:
                check_part(name,body)
                if required and name.startswith(spec['folder']) and name.lower().endswith('.docx'):
                    titles.append(section_title(body))
            except (OverflowError,UnicodeDecodeError):raise
            except Exception as exc:raise ValueError(f'{name!r}: {exc}') from exc
        if spec:
            missing=omitted(z.namelist(),spec)
            if required and all(titles):
                missing.extend('section '+k for k in required if k not in titles)
            elif len(titles)<len(required):
                missing.append(f'expected {len(required)} section documents, found {len(titles)}')
            if missing:
                raise ValueError('Missing required members per brief: '+', '.join(missing)[:800])
    if count==0:raise ValueError('empty archive')
    return count

if __name__=='__main__':
    from pathlib import Path
    path=Path(sys.argv[1])
    try:
        if any(x.is_symlink() for x in [path,*path.parents]):raise ValueError('linked output')
        if path.suffix.lower()=='.zip':print('Checked ZIP members',validate(path,json.loads(sys.argv[2]) if len(sys.argv)>2 else None,path.parent.parent if path.parent.name in ("output","outputs","deliverables") else None))
        elif path.stat().st_size>95*1024**2:raise OverflowError()
        else:check_part(path.name,path.read_bytes())
    except (OverflowError,UnicodeDecodeError):sys.exit(125)
