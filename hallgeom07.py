from hallfire07 import *
def tables(image):
    a=image.convert('L').point(lambda t:255-t)
    borders=[(i+j-1)//2 for i,j in groups(sum(t>125 for t in a.crop((0,y,a.width,y+1)).tobytes())>a.width*.38 for y in range(a.height))]
    for y,b in zip(borders,borders[1:]):
        if not 15<=b-y<=24:continue
        xs=[x for x in cols(a,y+3,b-2) if .1*a.width<x<.855*a.width]
        yield [cell(a,x,y,r,b) for x,r in zip(xs,xs[1:])]
def settings(image):
    items=list(tables(image))
    general=[c[1] for c in items if len(c)==3]
    floor=choose(general[1][-14:],[str(i) for i in range(400,1000,50)])
    height=choose(general[3][-19:],[str(i) for i in range(2800,4601,50)])
    width=choose(next(c[3] for c in items if len(c)==8),[str(i) for i in range(1200,2100,10)])
    return int(floor),int(height),int(width)
