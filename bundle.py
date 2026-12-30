# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Stage and verify multi-file engineering exports before replacing a destination."""
import tempfile,os,zipfile,io,csv
from pathlib import Path

def write_package(path,items,required):
    path=Path(path)
    if any(p.is_symlink() for p in [path,*path.parents]) or '..' in path.parts:raise ValueError('unsafe destination')
    if set(items)!=set(required) or not items:raise ValueError('member list mismatch')
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage=Path(tmp)/'stage.zip'
        with zipfile.ZipFile(stage,'w',zipfile.ZIP_DEFLATED) as z:
            for name,content in items.items():
                if name.endswith('.csv') and not isinstance(content,(bytes,str)):
                    buf=io.StringIO(newline='')
                    csv.writer(buf).writerows(content)
                    content=buf.getvalue()
                z.writestr(name,content)
        validate(stage)
        with zipfile.ZipFile(stage) as z:
            assert z.testzip() is None and set(z.namelist())==set(required)
        os.replace(stage,path)
