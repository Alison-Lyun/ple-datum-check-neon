# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Validate standalone builders inside the task container only."""
import ast, hashlib, json, pathlib, subprocess, sys, tempfile

def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else 'absent'

def check(path, previous, ext, seconds):
    if any(p.is_symlink() for p in [path,*path.parents]) or not path.is_file():
        raise ValueError('Missing or linked script')
    if fingerprint(path)==previous:
        raise ValueError('Original file unchanged; no new script delivered')
    code=path.read_bytes()
    tree=ast.parse(code)
    compile(tree,str(path),'exec')
    if not tree.body or isinstance(tree.body[-1],ast.Raise):
        raise ValueError('Empty program or unconditional final raise')
    if not ext:return
    with tempfile.TemporaryDirectory() as folder:
        dest=pathlib.Path(folder)/('check.'+ext)
        with tempfile.TemporaryFile() as log:
            result=subprocess.run([sys.executable,str(path.absolute()),str(dest)],
                cwd=folder,stdin=subprocess.DEVNULL,stdout=log,stderr=log,timeout=seconds)
            if result.returncode:
                log.seek(max(0,log.tell()-1000))
                raise ValueError('Build failed: '+log.read().decode(errors='replace'))
        if dest.is_symlink() or not dest.is_file() or not 0<dest.stat().st_size<=95*1024**2:
            raise ValueError('No usable file at argv[1]')
        if ext=='ifc':
            with dest.open('rb') as f:
                if not f.read(64).lstrip().startswith(b'ISO-10303-21;'):
                    raise ValueError('Invalid STEP header')
                f.seek(max(0,dest.stat().st_size-512))
                if b'END-ISO-10303-21;' not in f.read():
                    raise ValueError('Incomplete STEP file')
            import ifcopenshell,ifcopenshell.validate
            model=ifcopenshell.open(str(dest))
            if not model.by_type('IfcProject') or not any(e.Representation and any(r.Items for r in e.Representation.Representations) for e in model.by_type('IfcProduct')):
                raise ValueError('No project or physical geometry')
            logger=ifcopenshell.validate.json_logger()
            ifcopenshell.validate.validate(model,logger,express_rules=True)
            errors=[x for x in logger.statements if x.get('level')=='error']
            if errors:raise ValueError('IFC validation: '+str(errors[0]['message'])[:700])
        elif ext=='json':json.loads(dest.read_bytes())
        else:raise ValueError('Unsupported output type')

if __name__=='__main__':
    path=pathlib.Path(sys.argv[1])
    if len(sys.argv)==2:
        if any(p.is_symlink() for p in [path,*path.parents]):sys.exit(1)
        print(fingerprint(path))
    else:check(path,sys.argv[2],sys.argv[3],int(sys.argv[4]))
