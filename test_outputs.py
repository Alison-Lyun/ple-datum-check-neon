# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Read-only fault injection on copies. Usage: python test_outputs.py [older entry]."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
import subprocess, sys, importlib.util, hashlib

def load(base):
    spec=importlib.util.spec_from_file_location('checks',base/'inspect_archive.py')
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def rewrite(data,target,replacement):
    out=BytesIO()
    with ZipFile(BytesIO(data)) as src,ZipFile(out,'w',ZIP_DEFLATED) as dst:
        assert target in src.namelist()
        for n in src.namelist():
            if n!=target:dst.writestr(n,src.read(n))
            elif replacement is not None:dst.writestr(n,replacement)
    return out.getvalue()

def flaws(name,data):
    ext=Path(name).suffix.lower()
    if ext=='.docx':
        yield 'malformed XML',rewrite(data,'word/document.xml',b'<document>')
        yield 'empty body',rewrite(data,'word/document.xml',b'<document><body><p/></body></document>')
    elif ext=='.xlsx':
        with ZipFile(BytesIO(data)) as z:
            sheet=next(n for n in z.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml'))
        yield 'missing worksheet',rewrite(data,sheet,None)
        yield 'malformed XML',rewrite(data,sheet,b'<worksheet>')
    elif ext=='.csv':yield 'short CSV',data+b'\n"unclosed'
    elif ext=='.json':yield 'truncated JSON',data.rstrip()[:-1]
    elif ext in ('.ifc','.pdf','.dxf'):yield 'truncated '+ext,data[:len(data)//2]
    elif ext=='.py':yield 'invalid Python',data+b'\nif (\n'
    elif ext=='.md':yield 'blank text',b' \n '
    else:raise ValueError(ext)

def scale_cell(data):
    # A syntactically valid 10x error in a nonformula numeric cell.
    import re
    with ZipFile(BytesIO(data)) as z:
        for part in z.namelist():
            if not part.startswith('xl/worksheets/sheet') or not part.endswith('.xml'):continue
            sheet=z.read(part)
            for m in re.finditer(rb'<c\s([^>]*?)>([^<]*<v>)([-+0-9.eE]+)</v></c>',sheet):
                if b't="' in m[1] and b't="n"' not in m[1]:continue
                n=float(m[3])
                if not 0.01<abs(n)<1e8:continue
                updated=sheet[:m.start(3)]+str(10*n).encode()+sheet[m.end(3):]
                return rewrite(data,part,updated)
    return None

def check(entry):
    module=load(entry)
    counts=Counter();tested=Counter()
    with TemporaryDirectory() as tmp:
        def accepts(name,data):
            if name.endswith('.zip'):
                try:module.validate(BytesIO(data))
                except Exception:return False
                return True
            p=Path(tmp).resolve()/('output'+Path(name).suffix)
            p.write_bytes(data)
            script='import delivery,sys;print(delivery.check_command(sys.argv[1]))'
            cmd=subprocess.check_output([sys.executable,'-c',script,str(p)],cwd=entry,text=True)
            r=subprocess.run(['sh','-c',cmd],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            assert r.returncode not in (125,126,127)
            return r.returncode==0
        for p in sorted(Path(__file__).resolve().parent.glob('artifacts/*/files/**/*')):
            if not p.is_file():continue
            data=p.read_bytes()
            assert accepts(p.name,data),p.parent.name
            counts['originals']+=1
            if p.suffix=='.zip':
                with ZipFile(BytesIO(data)) as z:parts={n:z.read(n) for n in z.namelist() if not n.endswith('/')}
            else:parts={p.name:data}
            for n,raw in parts.items():
                counts['parts']+=1
                if n.endswith('.xlsx'):
                    changed=scale_cell(raw)
                    if changed:
                        counts['values tested']+=1
                        counts['values detected']+=int(not accepts(p.name,rewrite(data,n,changed)))

                for fault,changed in flaws(n,raw):
                    bad=rewrite(data,n,changed) if p.suffix=='.zip' else changed
                    tested[fault]+=1
                    counts[fault]+=int(not accepts(p.name,bad))
            assert hashlib.sha256(data).digest()==hashlib.sha256(p.read_bytes()).digest()
    print('originals accepted',counts['originals'],'parts',counts['parts'])
    for k in sorted(tested):print(k,counts[k],tested[k])
    print('faults detected',sum(counts[k] for k in tested),sum(tested.values()))
    print('numeric changes detected',counts['values detected'],counts['values tested'])
    return all(counts[k]==tested[k] for k in tested)
if __name__=='__main__':
    if len(sys.argv)>1:check(Path(sys.argv[1]).resolve())
    if not check(Path(__file__).resolve().parent):sys.exit(1)
