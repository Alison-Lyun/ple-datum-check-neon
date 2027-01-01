# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Offline check against a user-supplied rectangular verification example PDF."""
import re,sys
from pathlib import Path
import numpy as np
import pymupdf
from membrane import solve_field

def test_example(pdf):
    with pymupdf.open(pdf) as doc:
        raw=' '.join(' '.join(page.get_text().split()) for page in doc)
    text=re.sub(r'(?<=\d),(?=\d{3}\b)','',raw).split('Verification example')[-1]
    def number(label):
        return float(re.search(label+r'\s*([\d.]+)',text)[1])
    def group(label):
        return [float(v) for v in re.findall(r'[0-9.]+',re.search(label+r'([\d., and]+) ft resisting',text)[1])]
    x=number('rectangular diaphragm')
    y=number('east-west\\) by')
    step=number('mesh H =')
    modulus=number("G' =")
    ea=[number(a+' =') for a in ('EAx','EAy')]
    steel=float(re.search(r'Es = ([0-9,]+) ksi',raw)[1].replace(',',''))
    area=number('chord bars of A =')
    k=number('each of k =')
    rect=np.array([[0,0],[x,0],[x,y],[0,y]],float)
    lines={side:rect[[i,(i+1)%4]] for i,side in enumerate('SENW')}
    piers=[(s,a,k) for s in 'SN' for a in group('at x = ')]+[(s,b,k) for s in 'EW' for b in group('at y = ')]
    south=number('line load of')
    north=number('line and')
    loads=dict(S=[(0,x,np.array([south]))],N=[(0,x,np.array([-north]))],E=[],W=[])
    r=solve_field(step,rect,[],{'bay':rect},{'bay':modulus},ea,lines,dict.fromkeys(lines,area),steel,piers,loads,[(1,0.)])
    assert [r['elements'],r['nodes']]==list(map(int,re.search(r'elements / nodes (\d+) / (\d+)',text).groups()))
    reference=[float(v) for v in re.findall(r'reaction, x = [\d.]+ line ([\d.]+) kips',text)]
    actual=[float(r['wall'][s][0]) for s in 'WE']
    assert len(reference)==2 and np.allclose(reference,actual,atol=.005)
    assert abs(sum(actual)-number('applied resultant, Y'))<.005
    for label,value,precision in [('largest unit shear',r['shear'],1),('largest chord bar force',max(v[0] for v in r['forces'].values()),2),('largest displacement, Y',r['absolute'][0],4)]:
        assert round(float(value),precision)==number(label),(label,value)
        print(label,float(value))

if __name__=='__main__':
    test_example(Path(sys.argv[1]))
