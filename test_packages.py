# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Offline tests. Optional argument points to a local authorized dev task directory."""
from pathlib import Path
from requirements_zip import package_spec
from inspect_archive import validate,omitted
from test_outputs import rewrite
from io import BytesIO
from zipfile import ZipFile
import sys

def synthetic():
    text="""Save as `result.zip`.
## Inputs
1. `old.pdf`
## What to deliver
1. `bill.xlsx`
2. `appendix.md` (optional)
3. Report (`summary.md`, `.pdf` or `.docx`)
4. `templates/prototype.csv`
5. `../outside.csv`
6. `forms/`: one `.docx` per office.
A leading `output/` directory inside the archive is tolerated.
## Examples
1. `sample.csv`
"""
    spec=package_spec(text)
    assert len(spec['groups'])==3
    names=['bill.xlsx','summary.pdf','forms/east.docx']
    assert not omitted(names,spec)
    assert not omitted(['output/'+k for k in names],spec)
    for i in range(len(names)):
        assert len(omitted(names[:i]+names[i+1:],spec))==1
    assert omitted(['bill.xlsx','summary.docx','forms/data.csv'],spec)==['forms/*.docx']
    assert not package_spec('Review `input.zip` and issue a memo.')
    assert not package_spec('Create `out.zip`.\n## Inputs\n1. `copy.csv`')
    loc=package_spec('Prepare a zip.\n`out.zip` containing one per location S in {A, B}:\n1. `v-S.json`')
    assert loc['groups']==[('v-A.json',),('v-B.json',)]
    assert not omitted(['v-A.json','v-B.json'],loc)
    print('Synthetic package checks passed')

def replay(base):
    tests=flagged=archives=previous=0
    for z in sorted(Path(__file__).resolve().parent.glob('artifacts/*/files/**/*.zip')):
        task=next(p.name for p in z.parents if p.parent.name=='artifacts')
        instruction=(base/task/'instruction.md').read_text()
        spec=package_spec(instruction)
        raw=z.read_bytes()
        folder=base/task/'environment'/'filesystem'
        choices=[d for d in folder.iterdir() if d.is_dir() and not d.is_symlink() and (d/'task.md').is_file()] if folder.is_dir() else []
        project=choices[0] if len(choices)==1 else None
        validate(BytesIO(raw),spec,project)
        archives+=1
        with ZipFile(z) as f:
            for name in f.namelist():
                if name.endswith('/'):continue
                tests+=1
                broken=rewrite(raw,name,None)
                try:validate(BytesIO(broken))
                except ValueError:previous+=1
                try:validate(BytesIO(broken),spec,project)
                except ValueError as exc:
                    if not str(exc).startswith('Missing required members'):raise
                    flagged+=1
        assert raw==z.read_bytes()
    print(archives,'originals accepted, deletions detected without / with instruction',previous,flagged,'of',tests)

if __name__=='__main__':
    synthetic()
    if len(sys.argv)==2:replay(Path(sys.argv[1]))
