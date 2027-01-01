# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Synthetic PDF controls. Run with PyMuPDF and websockets installed."""
import base64,shlex,subprocess,sys,tempfile
from pathlib import Path
from drawing_view import params,references

def check():
    import pymupdf as pdf
    assert references('Compare P-1, F1 and CF-1 at 51P.')==['P-1','F1','CF-1']
    assert references('Read detail 07.')==['detail 07']
    args=dict(path='book.pdf',question='read tag')
    for add in (dict(labels=[]),dict(labels=['']),dict(labels=['Q1']*9),dict(labels=['Q1'],box=[0,0,1,1]),dict(path='a.jpg',labels=['Q1'])):
        try:params(dict(args,**add),'/filesystem')
        except ValueError:continue
        raise AssertionError(add)
    with tempfile.TemporaryDirectory() as root:
        def render(**kwargs):
            cmd,_=params(dict(args,**kwargs),'/filesystem')
            return subprocess.check_output([sys.executable,*shlex.split(cmd)[1:]],cwd=root,text=True).strip()
        doc=pdf.open()
        for i in range(4):
            p=doc.new_page(width=900,height=600)
            p.set_rotation(90*i)
            for j in range(3):
                x=300*j
                p.draw_rect(pdf.Rect(x+10,130,x+290,480))
                p.insert_text((x+30,160),f'DETAIL {i*3+j+1:02d}',fontsize=15)
                p.insert_text((x+30,240),str(1357+i*3+j))
            p.insert_text((25,50),'F10   M1   M1   A-1')
            if i==1:p.insert_text((50,330),'F1')
        doc.save(Path(root)/'book.pdf')
        for i,p in enumerate(doc):
            for j in range(3):
                rect=pdf.Rect(j*300+10,130,j*300+290,480)*p.rotation_matrix
                bounds=[v/d for v,d in zip(rect,[p.rect.width,p.rect.height]*2)]
                answer=render(question=f'Check detail {i*3+j+1:02d}.')
                pos,encoded=answer.splitlines()
                assert pos==f'page {i+1}' and base64.b64decode(encoded,validate=True)
                assert render(page=i+1,box=bounds)==encoded
        assert render(question='Read F1.').startswith('page 2\n')
        assert render(question='Read F1.',page=1)=='missing-label'
        assert render(question='Read F99.')=='missing-label'
        assert render(question='Read F1 and F99.')=='missing-label'
        assert render(question='Read M1.',page=2)=='not-unique'
        assert render(labels=['A-1'])=='not-unique'
        assert render(question='Read F1 and A-1.').startswith('page 2\n')
        assert render(question='Read F99.',box=[0,0,1,1])==render(page=1)
        for i in range(9):doc.new_page()
        doc.save(Path(root)/'long.pdf')
        assert render(path='long.pdf',question='Read F1.')=='page-required'
    print('12/12 automatic crops matched manual frames across four page rotations. Missing, repeated, partial, similar and long-document controls passed.')
if __name__=='__main__':check()
