# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Read numeric fields on scanned schedules using vector font exemplars."""
import numpy as np,pymupdf as pdf, re,math,openpyxl,ezdxf,itertools,json
from scipy import ndimage as ndi
from collections import defaultdict,Counter
from xml.etree import ElementTree as ET

def intervals(mask):
    return np.flatnonzero(np.diff(np.r_[False,mask,False])).reshape(-1,2)

def feature(img):
    yy,xx=np.nonzero(img)
    sub=img[yy.min():yy.max()+1,xx.min():xx.max()+1]
    return ndi.zoom(sub.astype(float),[24/sub.shape[0],17/sub.shape[1]],order=1)

def alphabet():
    table=[]
    for name in ['helv','tiro','cour']:
        with pdf.open() as doc:
            page=doc.new_page(width=2200,height=64)
            for i,c in enumerate('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'):
                if i>=62:break
                page.insert_text((33*i+2,45),c,fontname=name,fontsize=30)
            pix=page.get_pixmap(colorspace=pdf.csGRAY)
            im=np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width)<150
            for i,c in enumerate('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'):
                table.append((c,feature(im[:,33*i:33*i+33])))
    return np.array([t[0] for t in table]),np.stack([t[1] for t in table])

def scan(path,templates):
    chars,examples=templates
    with pdf.open(path) as d:
        pix=d[0].get_pixmap(matrix=pdf.Matrix(2.8,2.8),colorspace=pdf.csGRAY)
        im=np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width)<130
    for y,v in intervals(im.sum(axis=1)>2):
        if v-y<14 or v-y>57:continue
        line=''
        last=0
        for x,u in intervals(im[y:v].any(axis=0)):
            if x-last>6:line+=' '
            last=u
            glyph=im[y:v,x:u]
            height=glyph.any(axis=1).sum()
            if height<10:line+='.' if height<7 else ',';continue
            if u-x<4:line+='?';continue
            sample=feature(glyph)
            error=((examples-sample)**2).mean(axis=(1,2))
            i=error.argmin()
            line+=chars[i] if error[i]<.21 else '?'
        yield line.strip()

def certificates(root):
    templates=alphabet()
    def find(lines,pattern):
        line=next(r for r in lines if re.search(pattern,r,re.I))
        return line
    def number(token):
        return float(token.strip('?').translate(str.maketrans('oOlIsSB','0011558')))
    lab=list(scan(next(root.glob('site/*Analysis*.pdf')),templates))
    permits=[list(scan(p,templates)) for p in sorted(root.glob('site/*Discharge*.pdf'))]
    cond=number(find(lab,'conductance').split()[-1])
    hardness=number(find(lab,'hardness').split()[-1])
    ph=number(find(lab,'^ph ').split()[-1])
    water=number(find(lab,'samp..ng').split()[-1])
    total=find(permits[-1],'programme').split()[-2]
    cap=number(re.sub(r'[,\.]','',total))
    rate=number(find(permits[-1],'Vo.ume charge').split()[-3])
    limits=find(permits[0],'^ph ').split()
    hot=number(find(permits[0],'exceed').split()[-1])
    assert 0<ph<14 and 0<cond and cap>0 and rate>0
    # An amendment changing volume only carries the earlier point limits forward.
    metals={name:number(find(permits[0],pattern).split()[-2]) for name,pattern in [('zinc','^z.nc'),('copper','^copper')]}
    if min(metals.values())<=0:raise ValueError('Check scanned metal concentrations')
    return dict(metals=metals,cond=cond,ph=ph,hardness=hardness,water=water,cap=cap,rate=rate,lo=number(limits[1]),hi=number(limits[3]),hot=hot)

def text_pdf(f):
    with pdf.open(f) as d:return ' '.join(' '.join(p.get_text() for p in d).split())

def office(f):
    with zipfile.ZipFile(f) as z:
        return '\n'.join(''.join(t.text or '' for t in x.findall('.//{*}t')) for x in ET.fromstring(z.read('word/document.xml')).findall('.//{*}p'))

def rows(root,pattern,name=None):
    path=next(root.glob(pattern))
    wb=openpyxl.load_workbook(path,data_only=True)
    return list((wb[name] if name else wb.active).values)[1:]

def lookup(pattern,text):
    return float(re.search(pattern,text,re.I)[1].replace(',',''))

def operating_data(root):
    source=office(next(root.glob('site/*Availability*.docx')))
    shift=lookup(r'\$([\d.]+) per shift',source)
    meter=lookup(r'limited .*?to ([\d,]+) gallons',source)
    truck=lookup(r'trucked in, up to ([\d,]+)',source)
    prices=list(map(float,re.findall(r'\$([\d.]+) per 1,000',source)))
    periods=office(next(root.glob('site/*Utility*docx')))
    limits={int(k):int(v.replace(',','')) if v else 0 for k,line in re.findall(r'Project day (\d+)(.*)',periods) for v in [next(iter(re.findall(r'to ([\d,]+) gallons',line)),None)]}
    hire=office(next(root.glob('site/*Delivery*docx')))
    fleet={}
    for path in root.glob('vendor_data/*Skid*pdf'):
        t=text_pdf(path)
        model=re.search(r'FS-\d+',t)[0]
        curve=t.split('w.c.)')[1].split('Operation')[0].split()
        curve=np.array(curve,float).reshape(-1,2)
        for skid in sorted(set(re.findall(model+'-[A-Z]',source))):
            arrival=re.search(skid+r'[^\n]*?at hour (\d+)',hire)
            fleet[skid]=dict(curve=curve,load=lookup(r'([\d.]+) kW',t),rental=lookup(r'\$([\d.]+) per calendar',t),hose=lookup(r'hose connection ([\d.]+)',t),arrival=float(arrival[1]) if arrival else 0)
    lab=certificates(root)
    lab.update(shift=shift,meter=meter,truck=truck,prices=prices,limits=limits,haul=lookup(r'\$([\d.]+) per 1,000',office(next(root.glob('correspondence/*Discharge*.docx')))))
    return fleet,lab
