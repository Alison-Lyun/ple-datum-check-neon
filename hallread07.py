from hallscan07 import *
from statistics import median
def decode(image):
    prev=0
    for c,ts in rows(image):
        row=choose(c[0],'ABCDEF')
        qty=choose(c[2],[str(n) for n in range(10,50)])
        col=choose(c[3][:6],'ABCDEF')
        tile=choose(c[3],[col+'%02d'%n for n in range(prev+1,51)])
        prev=int(tile[1:])
        terms=[]
        for t in ts:
            w=choose(t,BAYS)
            if '—' in w and w[0].isdigit():
                w=choose(t[:5],'23456789')+w[1:]
            terms.append(w)
        n=sum(int(m[1] or 1) for w in terms if (m:=re.fullmatch(r'(\d*)([CN][12])',w)))
        yield row,qty,tile,n,terms
