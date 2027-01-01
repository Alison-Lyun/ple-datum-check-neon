# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Inject one 10x change per matching rule and worksheet into in-memory copies."""
from collections import Counter
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from pathlib import Path
from inspect_archive import table_issues
from test_outputs import scale_cell

def sheets(data):
    with ZipFile(BytesIO(data)) as z:
        for path in z.namelist():
            if path.startswith('xl/worksheets/') and path.endswith('.xml'):
                yield ET.fromstring(z.read(path))

def warnings(data):
    return sum(not ok for s in sheets(data) for *_,ok in table_issues(s))

def test():
    c=Counter()
    for path in sorted(Path(__file__).resolve().parent.glob('artifacts/*/files/**/*.zip')):
        with ZipFile(path) as archive:
            for n in archive.namelist():
                if not n.endswith('.xlsx'):continue
                c['books']+=1
                original=archive.read(n)
                changed=scale_cell(original)
                if changed:
                    c['first cell trials']+=1
                    c['first cell flags']+=int(warnings(changed)>warnings(original))
                found=False
                for tree in sheets(original):
                    checks=list(table_issues(tree))
                    if not checks:continue
                    found=True
                    c['identities']+=len(checks)
                    c['original flags']+=sum(not t[-1] for t in checks)
                    seen=set()
                    for key,ref,v,_,ok in checks:
                        if key in seen or abs(v)<1 or not ok:continue
                        seen.add(key)
                        node=tree.find(f".//{{*}}c[@r='{ref}']/{{*}}v")
                        prior=node.text
                        node.text=str(v*10)
                        c['total trials']+=1
                        c['flags']+=int(any(col==ref and not good for _,col,_,_,good in table_issues(tree)))
                        node.text=prior
                        c[key]+=1
                c['covered']+=int(found)
    print(c)
    if not c['total trials'] or c['flags']!=c['total trials']:raise AssertionError('missed a corrupted total')
if __name__=='__main__':test()
