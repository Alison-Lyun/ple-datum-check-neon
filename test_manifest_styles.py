# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Measure omission detection as only the typography of an instruction changes."""
from pathlib import Path
from zipfile import ZipFile
from collections import Counter
from io import BytesIO
from inspect_archive import validate
from test_outputs import rewrite
import sys,importlib.util,re

styles={'plain':('',''),'single':("'","'"),'double':('"','"'),'curly':('“','”'),'strong':('**','**')}
def cases(root):
    for z in sorted(Path(__file__).resolve().parent.glob('artifacts/*/files/**/*.zip')):
        task=next(p.name for p in z.parents if p.parent.name=='artifacts')
        instruction=(root/task/'instruction.md').read_text()
        base=root/task/'environment'/'filesystem'
        choices=[d for d in base.iterdir() if d.is_dir() and not d.is_symlink() and (d/'task.md').is_file()] if base.is_dir() else []
        project=choices[0] if len(choices)==1 else None
        yield task,z.read_bytes(),instruction,project

def experiment(root,reader):
    stats={k:Counter() for k in styles}
    for task,data,brief,project in cases(root):
        with ZipFile(BytesIO(data)) as f:files=[x for x in f.namelist() if not x.endswith('/')]
        broken=[rewrite(data,n,None) for n in files]
        for key,(left,right) in styles.items():
            text=re.sub(r'`([^`\n]+)`',lambda m:left+m[1]+right,brief)
            spec=reader(text)
            try:validate(BytesIO(data),spec,project)
            except ValueError as exc:
                print('Rejected original',task,key,str(exc)[:115])
                stats[key]['invalid']+=1
                continue
            stats[key]['valid']+=1
            for payload in broken:
                stats[key]['n']+=1
                try:validate(BytesIO(payload),spec,project)
                except ValueError as exc:
                    if not str(exc).startswith('Missing required members'):raise
                    stats[key]['caught']+=1
    print({k:dict(v) for k,v in stats.items()},flush=True)
    return stats

def controls(reader):
    # Unrelated fields and output-like examples are not mandatory members.
    negatives=['1. templates/blank.xlsx','2. ../cost.csv','- old.pdf (for reference only)',
               '1. inputs/calibration.csv','1. draft.docx (optional)','1. results.csv or results.xlsx',
               '1. output.zip','1. example.xlsx','* logger.json (provided input)',
               '1. totals.csv (when applicable)','1. map.dxf (if needed)',
               '### Inputs\n1. survey.pdf','### References\n- method.pdf',
               '### Optional\n- log.csv','### Templates\n- form.xlsx',
               '1. https://example.invalid/out.pdf','1. sample_template.xlsx','1. 3.14 m elevation',
               '- detail.jpg (not required)','1. file.json, file.csv']
    for item in negatives:
        text='Write release.zip containing the following files:\n'+item
        assert not reader(text),item
    for verb in ['Read','Unpack','Open','Extract','Download','Inspect']:
        assert not reader(verb+' source.zip containing inputs:\n1. survey.csv'),verb
    for opening,closing in [('"','"'),('“','”'),('‘','’'),("'","'"),('**','**')]:
        text='Write pack.zip containing these files:\n1. '+opening+'Load summary.xlsx'+closing+'\n2. '+opening+'plots/plan A.pdf'+closing
        assert reader(text)['groups']==[('Load summary.xlsx',),('plots/plan A.pdf',)]
    print(len(negatives)+6,'exclusions and 5 independent filename pairs passed')

if __name__=='__main__':
    spec=importlib.util.spec_from_file_location('reader',Path(sys.argv[2])/'requirements_zip.py')
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    current=Path(sys.argv[2]).resolve()==Path(__file__).resolve().parent
    if current:controls(mod.package_spec)
    stats=experiment(Path(sys.argv[1]),mod.package_spec)
    if current:assert all(n['caught']==n['n'] and not n['invalid'] for n in stats.values())
