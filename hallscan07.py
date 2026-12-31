"""Small printed schedule reader. Glyphs are hand drawn, widths are in cap heights."""
from PIL import Image
from functools import lru_cache
import math,re
FONT={
'0':[14,17,17,17,17,17,14],'1':[12,4,4,4,4,4,14],'2':[14,17,1,2,4,8,31],'3':[30,1,1,14,1,1,30],'4':[2,6,10,18,18,31,2],'5':[31,16,30,1,1,1,30],'6':[14,16,30,17,17,17,14],'7':[31,1,2,2,4,4,8],'8':[14,17,17,14,17,17,14],'9':[14,17,17,15,1,1,14],
'A':[4,10,10,10,17,31,17],'B':[30,17,17,30,17,17,30],'C':[15,16,16,16,16,16,15],'D':[30,17,17,17,17,17,30],'E':[31,16,16,30,16,16,31],'F':[31,16,16,30,16,16,16],
'N':[17,25,25,21,19,19,17],'P':[30,17,17,30,16,16,16],'S':[15,16,16,14,1,1,30],'U':[17,17,17,17,17,17,14],'—':[0,0,0,0,31,0,0]}
def groups(flags):
    prev=False
    for i,on in enumerate([*flags,False]):
        if on and not prev:start=i
        if prev and not on:yield start,i
        prev=on
def trim(a):
    x=[i for i,v in enumerate(a) if max(v)>32]
    return a[x[0]:x[-1]+1] if x else []
def cell(img,x,y,r,b):
    a=img.crop((x+3,y+3,r-2,b-2))
    rows=[list(a.crop((0,j,a.width,j+1)).tobytes()) for j in range(a.height)]
    return trim(list(zip(*(t for t in rows if max(t)>32))))
def terms(a):
    parts=[];piece=[]
    for lo,hi in groups(max(c)>22 for c in a):
        patch=a[lo:hi]
        if hi-lo<=2 and max(sum(t) for t in zip(*patch)) and sum(max(t)>22 for t in zip(*patch))<=2 and len(a[0])>=6:
            parts.append(trim(a[len(piece):lo]))
            piece=a[:hi]
    parts.append(trim(a[len(piece):]))
    return [p for p in parts if len(p)>2]
@lru_cache(None)
def glyphs(word):
    w=[]
    for c in word:
        g=FONT[c]
        cols=[[(n>>j)&1 for n in g] for j in range(4,-1,-1)]
        if c=='—':cols=cols+cols[:3]
        if c=='1':cols=cols[1:4]
        if c=='1':w.append([0]*7)
        w+=cols+[[0]*7]
        if c=='1':w.append([0]*7)
    return trim([[255*v for v in col] for col in w])
@lru_cache(None)
def shape(word,width,height):
    old=glyphs(word)
    im=Image.frombytes('L',(len(old),7),bytes(v for row in zip(*old) for v in row))
    return tuple(im.resize((width,height),Image.Resampling.BILINEAR).tobytes())
@lru_cache(None)
def shapes(word,n,h):
    vectors=[]
    for l in range(3):
        for r in range(3):
            w=n-l-r
            if w<2:continue
            m=shape(word,w,h)
            norm=math.sqrt(sum(x*x for x in m))
            vectors.append(([0 if j<l or j>=n-r else m[i*w+j-l]/norm for i in range(h) for j in range(n)],.003*(l+r)))
    return vectors
def score(a,word):
    n,h=len(a),len(a[0])
    w0=sum(5.15 if x.isdigit() else 8 if x=='—' else 5.55 for x in word)*h/7
    delta=n-w0
    if abs(delta)>4:return 100+abs(delta)
    values=[v for row in zip(*a) for v in row]
    norm=math.sqrt(sum(v*v for v in values))
    return min(1-sum(x*y for x,y in zip(m,values))/norm+penalty for m,penalty in shapes(word,n,h))+.01*delta**2
def choose(a,options):return min(options,key=lambda token:score(a,token))
def cols(a,lo,hi):
    mat=[a.crop((0,j,a.width,j+1)).tobytes() for j in range(lo,hi)]
    return [(l+h-1)//2 for l,h in groups(min(t)>65 for t in zip(*mat))]
BAYS=[prefix+kind for prefix in ['']+list('23456789') for kind in ('C1','C2','N1','N2','SP','CU','—600','—800')]+['CA']
def rows(image):
    a=image.convert('L').point(lambda t:255-t)
    borders=[(i+j-1)//2 for i,j in groups(sum(t>125 for t in a.crop((0,y,a.width,y+1)).tobytes())>a.width*.38 for y in range(a.height))]
    for y,b in zip(borders,borders[1:]):
        if not 15<=b-y<=24:continue
        xs=cols(a,y+3,b-2)
        for j in range(len(xs)-12):
            q=xs[j:j+13]
            if max(r-l for l,r in zip(q,q[1:]))!=q[6]-q[5] or q[6]-q[5]<a.width*.23:continue
            c=[cell(a,x,y,r,b) for x,r in zip(q,q[1:])]
            if not all(c) or len(c[0])>8:continue
            terms0=terms(c[5])
            yield c,terms0
            break
