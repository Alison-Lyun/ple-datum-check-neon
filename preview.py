# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Bounded input previews. No macros, formula evaluation or external links."""
import csv,json,sys,zipfile,re,itertools
from decimal import Decimal,localcontext
from pathlib import Path

def sample(p):
    if p.is_absolute() and not p.is_relative_to('/app'):return
    if '..' in p.parts or any(x.is_symlink() for x in [p,*p.parents]):return
    if not p.is_file() or p.stat().st_size>25*1024**2:return
    suffix=p.suffix.lower()
    if suffix in ('.csv','.tsv'):
        with p.open(encoding='utf-8-sig',newline='') as stream:
            rows=csv.reader(stream,delimiter=',' if suffix=='.csv' else '\t')
            first=list(itertools.islice(rows,3))
            view={'first_rows':[[s[:56] for s in row[:8]] for row in first]}
            if not first or p.stat().st_size>512000 or not 1<len(first[0])<=24:return view
            table=first+list(itertools.islice(rows,9999))
            if len(table)>10001 or len(table)<2 or any(len(r)!=len(first[0]) for r in table):return view
            header=first[0]
            if len(set(header))!=len(header) or not all(re.search('[A-Za-z]',k) for k in header):return view
            if any(re.search(r'(?i)\b(?:grand\s+total|sub[- ]?total|total|sum)\b|小计|合计|总计',cell) for r in table for cell in r):return view
            for i,k in enumerate(header):
                if re.search(r'(?i)(?:^|[ _-])(?:units?|uom)(?:$|[ _-])|单位',k) and len({r[i].strip() for r in table[1:]})>1:return view
            sums={}
            with localcontext() as ctx:
                ctx.prec=64
                for i,k in enumerate(header):
                    if re.search(r'(?i)(?:^|[ _-])(?:id|number|code|year|index|date)(?:$|[ _-])',k):continue
                    col=[r[i].strip() for r in table[1:]]
                    if all(len(v)<=25 and re.fullmatch(r'[+-]?\d+(?:\.\d+)?',v) for v in col):
                        sums[k]=str(sum(map(Decimal,col)))
            view['data_rows']=len(table)-1
            if sums:view['raw_column_sums_check_units_and_subtotals']=sums
            return view
    if suffix=='.xlsx':
        with zipfile.ZipFile(p) as z:
            if sum(i.file_size for i in z.infolist())>64*1024**2:return
        import openpyxl
        doc=openpyxl.load_workbook(p,read_only=True,keep_links=False,data_only=False)
        try:return {'tabs':[[s.title[:55],s.max_row,s.max_column] for s in doc.worksheets[:8]]}
        finally:doc.close()
    if suffix=='.pdf':
        import fitz
        with fitz.open(p) as doc:
            return {'pages':len(doc),'first_page_points':list(doc[0].rect),'first_text':doc[0].get_text()[:320]}
    if suffix=='.dxf':
        import ezdxf,collections
        doc=ezdxf.readfile(p)
        return {'insunits_code':doc.units,'modelspace_types':collections.Counter(e.dxftype() for e in doc.modelspace()).most_common(8),'layers':[x.dxf.name[:40] for x in doc.layers][:10]}

def index(root):
    # Only descend into ordinary project directories, never tool or system roots.
    import collections,itertools
    counts=collections.Counter()
    entries=[]
    pending=[root]
    cap=1500
    excluded={'output','outputs','deliverables','node_modules','tools','venv','tests','__pycache__'}
    while pending and cap>0:
        folder=pending.pop(0)
        try:files=sorted(itertools.islice(folder.iterdir(),cap))
        except OSError:continue
        for f in files:
            cap-=1
            if f.name.startswith('.') or f.is_symlink() or f.name.lower() in excluded:continue
            if f.is_dir() and len(f.relative_to(root).parts)<6:
                pending.append(f)
            elif f.is_file() and f.suffix.lower() in {'.pdf','.csv','.xlsx','.tsv','.md','.dxf','.ifc','.png','.jpg','.docx','.json','.txt'}:
                counts[f.suffix.lower()]+=1
                entries.append(f.relative_to(root))
    return counts,entries

def locate(refs,root):
    counts,files=index(root)
    found=[]
    for r in refs:
        ref=Path(r)
        if ref.is_absolute() or '..' in ref.parts:continue
        options=[x for x in files if x==ref or x.name==ref.name]
        if len(options)==1:found.extend(options)
    def priority(x):
        return (x not in found,x.name.lower()!='readme.md',len(x.parts),str(x))
    files.sort(key=priority)
    chosen={}
    for f in files:
        chosen.setdefault(f.suffix.lower(),str(f))
    return {'file_counts':dict(counts),'example_paths':list(chosen.values())[:10]},list(dict.fromkeys(found))

if __name__=='__main__':
    previews={}
    refs=sys.argv[1:6]
    if Path.cwd()==Path('/filesystem') or Path.cwd().is_relative_to('/app/files'):
        summary,located=locate(refs,Path('.'))
        if summary['file_counts']:previews['workspace']=summary
        refs=list(dict.fromkeys([str(f) for f in located]+refs))
    for name in refs[:5]:
        try:
            info=sample(Path(name))
            if info:previews[name]=info
        except Exception:continue
    print(json.dumps(previews))
