# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Measure repeated, same-scale symbols in raster plans from a tabular legend."""
from pathlib import Path
from collections import Counter
from PIL import Image
import numpy as np
from scipy import ndimage as nd
import re

def raster(path):
    with Image.open(path) as im:return np.asarray(im.convert('L'))<128

def spans(vector):
    edges=np.diff(np.r_[False,vector,False].astype(int))
    return list(zip(np.flatnonzero(edges>0).tolist(),np.flatnonzero(edges<0).tolist()))

def trim(a):
    y,x=np.nonzero(a)
    return a[y.min():y.max()+1,x.min():x.max()+1]

def legend(path,marks):
    a=raster(path)
    lines=[(lo+hi)//2 for lo,hi in spans(a.mean(axis=1)>.60)]
    for t,b in zip(lines,lines[1:]):
        pitch=(b-t)/len(marks)
        if pitch<18:continue
        bands=[]
        for cy in np.arange(len(marks))+.5:
            band=a[int(t+pitch*(cy-.33)):int(t+pitch*(cy+.33))]
            bands.append(band)
        # Gap columns in every cell isolate the narrow left-hand icon column.
        ink=np.concatenate(bands,axis=0)
        groups=spans(nd.binary_closing(ink.any(0),structure=np.ones(5)))
        for l,r in groups:
            if r-l<pitch*.15:continue
            if r-l>pitch*.94:break
            if all(row[:,l:r].any() for row in bands):
                masks=[trim(row[:,l:r]) for row in bands]
                if min(min(m.shape) for m in masks)>.1*pitch:
                    return dict(zip(marks,masks))
    raise ValueError('no uniformly spaced symbol table')

def detect(path,templates):
    a=raster(path)
    # An interrupted outline (dashes, center mark) is anchored by its
    # largest connected component. Compare the whole symbol including gaps.
    index={}
    for k,m in templates.items():
        label,n=nd.label(m,np.ones((3,3)))
        parts=nd.find_objects(label)
        for anchor in sorted(parts,key=lambda r:m[r].sum(),reverse=True)[:2]:
            y,x=anchor
            h,w=m[anchor].shape
            if h*w<45:continue
            for i in range(max(1,h-3),h+4):
                for j in range(max(1,w-3),w+4):
                    index.setdefault((i,j),[]).append((k,m,y.start,x.start))
    labels,n=nd.label(a,np.ones((3,3)))
    boxes=nd.find_objects(labels)
    del labels
    hits=[]
    for y,x in boxes:
        h,w=y.stop-y.start,x.stop-x.start
        for k,m,dy,dx in index.get((h,w),[]):
            mh,mw=m.shape
            sy,sx=y.start-dy,x.start-dx
            crop=a[sy-2:sy+mh+2,sx-2:sx+mw+2]
            if crop.shape!=(mh+4,mw+4):continue
            if not .65*m.sum()<=crop.sum()<=1.85*m.sum():continue
            center=crop[2:-2,2:-2]
            if np.count_nonzero(center!=m)>m.sum()*1.12:continue
            windows=np.lib.stride_tricks.sliding_window_view(crop,m.shape)
            error=(windows!=m).sum((2,3))/(windows.sum((2,3))+m.sum())
            i,j=np.unravel_index(error.argmin(),error.shape)
            if error[i,j]<.16:
                hits.append((float(error[i,j]),k,int(sx+j-2+mw//2),int(sy+i-2+mh//2)))
    # Broken circular outlines may have different dash phases at two
    # plotting scales. Compare the shape of the reconnected outline.
    for k,m in templates.items():
        if nd.label(m,np.ones((3,3)))[1]<8:continue
        mh,mw=m.shape
        proto=nd.maximum_filter(m,5)
        for y,x in boxes:
            if abs(x.stop-x.start-mw)>2 or y.stop-y.start>mh or y.stop-y.start<3:continue
            cx,cy=(x.start+x.stop)//2,(y.start+y.stop)//2
            v=a[cy-mh//2:cy-mh//2+mh,cx-mw//2:cx-mw//2+mw]
            if v.shape!=m.shape or not .78*m.sum()<v.sum()<1.32*m.sum():continue
            con=nd.maximum_filter(v,5)
            diff=np.count_nonzero(con!=proto)/(con.sum()+proto.sum())
            if diff<.105:hits.append((float(diff),k,cx,cy))
    result=[]
    for error,k,x,y in sorted(hits):
        if not any(abs(x-u)<7 and abs(y-v)<7 for _,u,v,_ in result):
            result.append((k,x,y,round(error,3)))
    return result

def table(s):
    for line in s.splitlines():
        if line.startswith('|') and '---' not in line:
            yield [v.strip(' *`') for v in line.strip().strip('|').split('|')]

def scan(root):
    inputs=[p for p in root.rglob('*') if p.is_file() and not any(x.is_symlink() for x in [p,*p.parents]) and not any(x.startswith('.') or x in ('output','tests','archive') for x in p.relative_to(root).parts)]
    docs={p:p.read_text(errors='replace') for p in inputs if p.suffix.lower()=='.md' and p.stat().st_size<200000}
    schedule=next(v for p,v in docs.items() if 'schedule' in p.stem.lower() and re.search(r'(?i)\|\s*type mark\s*\|',v))
    rows=[r for r in table(schedule) if re.fullmatch(r'[A-Z]+[0-9]+',r[0])]
    marks={r[0]:r for r in rows}
    key=next(p for p in inputs if p.suffix.lower()=='.png' and 'legend' in p.stem.lower())
    shapes=legend(key,marks)
    sheets=sorted(p for p in inputs if p.suffix.lower()=='.png' and 'plan' in p.stem.lower() and ('device' in p.stem.lower() or 'enlarged' in p.stem.lower()))
    return marks,docs,shapes,sheets
