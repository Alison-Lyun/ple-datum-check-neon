from hallread07 import *
def blocks(img,hexcolor):
    col=tuple(bytes.fromhex(hexcolor))
    a=img.convert('RGB').crop((0,0,int(img.width*.64),int(img.height*.74)))
    pixels=a.load()
    ys={}
    for y in range(a.height):
        xs=[x for x in range(a.width) if pixels[x,y]==col]
        if xs:ys[y]=xs
    for y,b in groups(i in ys for i in range(a.height)):
        if b-y<6:continue
        xs=set(x for i in range(y,b) for x in ys[i])
        for l,r in groups(i in xs for i in range(a.width)):
            if r-l>6:yield (l+r)/2,(y+b)/2,r-l,b-y
def grid(img):
    from collections import Counter
    a=img.convert('RGB').crop((0,0,int(img.width*.64),int(img.height*.74)))
    counts=[Counter(),Counter()]
    for i,p in enumerate(a.getdata()):
        if p==(216,220,225):
            counts[0][i%a.width]+=1
            counts[1][i//a.width]+=1
    xy=[]
    for c in counts:
        lines=sorted(i+.5 for i,v in c.items() if v>max(c.values())*.35)
        step=sum(y-x for x,y in zip(lines,lines[1:]) if y-x<1.5*median(v-u for u,v in zip(lines,lines[1:])))/sum(y-x<1.5*median(v-u for u,v in zip(lines,lines[1:])) for x,y in zip(lines,lines[1:]))
        n=round((lines[-1]-lines[0])/step)
        step=(lines[-1]-lines[0])/n
        indices=[round((x-lines[0])/step) for x in lines]
        mean=sum(lines)/len(lines)
        center=sum(indices)/len(lines)
        step=sum((i-center)*(x-mean) for i,x in zip(indices,lines))/sum((i-center)**2 for i in indices)
        xy.append((mean-(center+1)*step,mean+(n+1-center)*step,step/600))
    return xy
def readplan(img):
    (x0,x1,k),(y0,y1,j)=grid(img)
    def locate(c):
        return sorted((round((y1-y)/j),round((x-x0)/k),w,h) for x,y,w,h in blocks(img,c))
    return (round((x1-x0)/k),round((y1-y0)/j)),locate('cfe3dc'),locate('5c6472'),locate('fff3bf')
def runs(image):
    for row,qty,tile,n,terms in decode(image):
        pieces=[]
        for w in terms:
            m=re.fullmatch(r'(\d*)(\D.+)',w)
            count,kind=m.groups()
            pieces+=[kind]*int(count or 1)
        yield row,(ord(tile[0])-65)*600,(int(tile[1:])-1)*600,n,pieces
def chain(parts,start):
    for part in parts:
        width=int(part[1:]) if part.startswith('—') else 800 if part.startswith('N') else 600
        yield part,start,width
        start+=width
