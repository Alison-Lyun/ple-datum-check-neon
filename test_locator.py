# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Offline, independent of the serving harness. Requires mlx-lm on Apple Silicon.
Usage: python test_locator.py TASKS LABELS MODEL
TASKS has one subdirectory per task with instruction.md. LABELS is a local
JSON object keyed by directory name. Label each brief with its explicit outer
deliverable basename or NONE when the name is unspecified. Label before running.
MODEL is a local model directory. Prints only aggregate-compatible measurements.
"""
import json,re,sys,time
from pathlib import Path
def focus(text,budget=1200):
    # Rank snippets by proximity of a destination phrase to a concrete filename.
    files=r'(?<![\w.])(?:[\w./-]+)\.[A-Za-z][A-Za-z0-9]{0,6}\b'
    rows=[]
    for m in re.finditer(files,text):
        a,b=m.span()
        if b-a>360:continue
        prefix=text[max(a-115,0):a].lower()
        score=4*bool(re.search(r'(?i)\b(?:output|outputs|submission|deliverables)/',m[0]))+3*bool(re.search(r'\b(?:save[d]?|submit|write|deliver|output|export|return|produce|create|generate|put|place|named|called)\b',prefix))
        score-=4*bool(re.search(r'(?i)template|example|sample|readme|optional|default',prefix[-45:]+m[0]))
        if score>0:rows.append((-score,a,b))
    selected=[];used=0
    for _,a,b in sorted(rows):
        lo=max(0,a-115);hi=min(len(text),b+48)
        if any(x<=a and b<=y for x,y in selected):continue
        if used+hi-lo+5>budget:continue
        selected.append((lo,hi));used+=hi-lo+5
        if len(selected)==4:break
    return '\n...\n'.join(text[a:b] for a,b in sorted(selected)) or text[:budget]

if __name__=='__main__':
 from mlx_lm import load,generate
 from mlx_lm.sample_utils import make_sampler
 root,labels,model_path=map(Path,sys.argv[1:])
 expected_names=json.loads(labels.read_text())
 model,tok=load(str(model_path))
 label=model_path.name
 for i,f in enumerate(sorted(root.glob('*/instruction.md'))):
    expected=expected_names[f.parent.name]
    text=f.read_text()
    assert expected=='NONE' or (expected in text and Path(expected).name==expected)
    snippets={'head':text[:1200],'split':text if len(text)<=1200 else text[:597]+'\n...\n'+text[-598:],'focus':focus(text)}
    for k in list(snippets)[i%3:]+list(snippets)[:i%3]:
        msgs=[dict(role='system',content='Identify the one required final local deliverable filename in this excerpt. Reply with the exact basename including extension, no path. For an archive give only the outer filename. Exclude examples, inputs and files made by running a submitted script. If no filename is required reply NONE. No explanation.'),dict(role='user',content=snippets[k])]
        prompt=tok.apply_chat_template(msgs,tokenize=False,add_generation_prompt=True)
        start=time.monotonic()
        pred=generate(model,tok,prompt=prompt,max_tokens=40,sampler=make_sampler(temp=0),verbose=False)
        res=pred.strip().strip('`')
        print(json.dumps(dict(i=i,view=k,model=label,exact=res==expected,basename=res.split('/')[-1]==expected,visible=expected=='NONE' or expected in snippets[k],named=expected!='NONE',input=len(tok.encode(prompt,add_special_tokens=False)),output=len(tok.encode(pred,add_special_tokens=False)),sec=round(time.monotonic()-start,3))),flush=True)
