# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Check ZIP data without extraction, network access, or executing any contents."""
import csv,io,json,stat,sys,zipfile
from pathlib import PurePosixPath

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
            ext=p.suffix.lower()
            if ext in ('.xlsx','.docx','.pptx'):
                with zipfile.ZipFile(io.BytesIO(body)) as doc:
                    element={'.xlsx':'xl/workbook.xml','.docx':'word/document.xml','.pptx':'ppt/presentation.xml'}[ext]
                    if element not in doc.namelist() or '[Content_Types].xml' not in doc.namelist():
                        raise ValueError('incomplete office package')
            if ext=='.json':json.loads(body)
            if ext=='.csv':
                rows=csv.reader(io.StringIO(body.decode('utf-8-sig')),strict=True)
                first=next(rows,[])
                if not first or any(row and len(row)!=len(first) for row in rows):
                    raise ValueError('inconsistent CSV columns')
    if count==0:raise ValueError('empty archive')
    return count

if __name__=='__main__':
    try:print('Checked ZIP members', validate(sys.argv[1]))
    except (OverflowError,UnicodeDecodeError):sys.exit(125)
