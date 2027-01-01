# Copyright 2027 Datum Check contributors. Apache-2.0.
from pathlib import Path
import sys,os,base64,json,shlex,subprocess,random
# Run with build or score, plus normal or small, in a fresh scratch directory.
# Build requires PyMuPDF and websockets. Score requires mlx_vlm and a local
# Qwen3-VL-4B-Instruct-4bit model directory supplied via VISION_MODEL.
mode,size=sys.argv[1:3]
assert size in ('normal','small') and mode in ('build','score')
small=size=='small'
if mode=='build':import drawing_view as v
root=Path('synthetic-'+size)
root.mkdir(exist_ok=mode=='score')
if sys.argv[1]=='build':
    import pymupdf as pdf
    rng=random.Random(214 if small else 212)
    doc=pdf.open()
    cases=[]
    for page in range(4):
        sheet=doc.new_page(width=2200,height=1500)
        for y in range(4):
            for x in range(4):
                left,top=550*x,375*y
                sheet.draw_rect(pdf.Rect(left+4,top+4,left+545,top+370),width=1.1)
                sheet.insert_text((left+28,top+48),f'DETAIL {y*4+x+1:02d}   PIPE RUN   REV {page+1}',fontsize=16)
                vals=[rng.randrange(1050,9950),round(rng.randrange(100,8200)/10,1),rng.randrange(20,99)]
                for k,(title,val) in enumerate(zip(['LENGTH','OUTSIDE DIA','INSULATION'],vals)):
                    sheet.insert_text((left+104,top+195+k*26),f'{title}   {val} mm',fontsize=6.25 if small else 10.5)
                for dy in (100,115):sheet.draw_line((left+54,top+dy),(left+446,top+dy),width=1.25)
                for xx in (54,446):sheet.draw_line((left+xx,top+85),(left+xx,top+132),width=1.5)
                if y*4+x==([7,8,12,1] if small else [14,2,9,4])[page]:cases.append((page+1,x,y,vals))
    doc.save(root/'sheets.pdf')
    (root/'labels.json').write_text(json.dumps(cases))
    for page,x,y,_ in cases:
        for mode,box in [('whole',[0,0,1,1]),('region',[x/4,y/4,(x+1)/4,(y+1)/4]),('auto',None)]:
            args=dict(path='sheets.pdf',page=page,question=f'Read detail {y*4+x+1:02d}.')
            if box is not None:args['box']=box
            cmd,_=v.params(args,'/filesystem')
            a=shlex.split(cmd)
            out=subprocess.check_output([sys.executable,*a[1:]],cwd=root,text=True).strip()
            if out=='narrow':raise ValueError('narrow')
            data=base64.b64decode(out)
            f=root/f'{mode}{page}.{"png" if data.startswith(bytes([137])) else "jpg"}'
            f.write_bytes(data)
            print(f,len(data))
else:
    import mlx_vlm as vl,mlx.core as mx
    model,processor=vl.load(os.environ['VISION_MODEL'])
    for page,x,y,vals in json.loads((root/'labels.json').read_text()):
        for mode in (['whole','region'] if page%2 else ['region','whole'])+['auto']:
            f=next(root.glob(f'{mode}{page}.*'))
            q=f'Read detail {y*4+x+1:02d}. Return a JSON array of three numbers [length, outside diameter, insulation] in millimeters, in order. Do not round. No other text.'
            prompt=vl.apply_chat_template(processor,model.config,q,num_images=1)
            a=vl.generate(model,processor,prompt,image=[str(f)],max_tokens=56,temperature=0.,verbose=False)
            try:pred=json.loads(a.text.strip());ok=sum(v==w for v,w in zip(vals,pred))
            except Exception:ok=0
            print(page,mode,ok,a.text[:80].replace('\n',' '),flush=True)
            mx.clear_cache()
