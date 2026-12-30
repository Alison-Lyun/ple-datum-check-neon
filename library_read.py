# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Bounded read-only extractor, runs inside a task's document workspace."""
from pathlib import Path
import csv,sys,re,json,math,collections,itertools,subprocess,email,email.policy

def words(x):
    return {s[:7] for s in re.findall(r'[a-z0-9]+',x.lower()) if len(s)>2 and s not in 'and can for that the this you your from are what how any with file one our output review when which not any have under'.split()}

def read(p):
    ext=p.suffix.lower()
    if ext=='.pdf':
        return subprocess.run(['pdftotext','-layout','-l','10',str(p.resolve()),'-'],capture_output=True,timeout=5).stdout[:50000].decode('utf8','replace')
    if ext=='.docx':
        import docx
        d=docx.Document(p)
        return '\n'.join([x.text for x in d.paragraphs]+[' | '.join(c.text for c in r.cells) for t in d.tables[:8] for r in t.rows[:60]])
    if ext=='.xlsx':
        import openpyxl
        doc=openpyxl.load_workbook(p,read_only=True,data_only=True,keep_links=False)
        try:
            return '\n'.join(s.title+'\n'+'\n'.join(' | '.join(str(c) if c is not None else '' for c in row) for row in s.iter_rows(max_row=min(s.max_row or 60,100),max_col=min(s.max_column or 12,16),values_only=True)) for s in doc.worksheets[:5])
        finally:doc.close()
    if ext=='.eml':
        m=email.message_from_bytes(p.read_bytes(),policy=email.policy.default)
        return str(m['Subject'])+' '+str(m['Date'])+' '+m.get_body(('plain',)).get_content()
    with p.open(encoding='utf-8-sig',errors='replace') as f:return f.read(360000 if p.name.startswith("log.") else 50000)

def search(query):
    terms=words(query)
    docs=[]
    for p in itertools.islice(Path('.').rglob('*'),1500):
        if any(x.startswith('.') or x in {'output','outputs','deliverables','tests','tools'} for x in p.parts):continue
        if any(q.is_symlink() for q in [p,*p.parents]):continue
        if (p.name!='controlDict' and p.suffix.lower() not in ('.pdf','.txt','.md','.csv','.xlsx','.docx','.eml')) or not p.is_file() or p.stat().st_size>15000000:continue
        docs.append(p)
    if 'cost_review' in globals():
        try:
            review=cost_review(docs,query)
            if review:return {'Reconciled unit costs':review}
        except Exception:pass
    special=solver_review(docs,query,read) if "solver_review" in globals() else None
    if special:return special
    docs=[p for p in docs if p.name!="controlDict"]
    tf=collections.Counter(w for p in docs for w in words(str(p)))
    def weight(k):return math.log(1+len(docs)/(1+tf[k]))
    def rank(p):return sum(weight(k) for k in terms&words(p.stem))+0.2*sum(weight(k) for k in terms&words(str(p.parent)))
    snippets=[]
    full={}
    for p in sorted(docs,key=lambda p:(-rank(p),str(p)))[:32]:
        try:text=read(p)
        except Exception:continue
        lines=[re.sub(r'\s+',' ',x.strip())[:350] for x in text.splitlines() if x.strip()]
        if not lines:continue
        full[p.name]=text
        def score(i):
            value=sum(weight(k) for k in terms&words(lines[i]))
            if re.search(r'±|≤|≥|\b(?:shall|supersed\w+|override|exception|must|governs|controlling|due|revised)\b',lines[i],re.I):value+=3
            if re.search(r'\d',lines[i]) and terms&words(lines[i]):value+=2
            return value
        ids=sorted(range(len(lines)),key=lambda i:-score(i))
        use={0}
        for i in ids:
            if sum(len(lines[j]) for j in use)>1150:break
            use.update(range(max(0,i-1),min(len(lines),i+2)))
        snippet='\n'.join(lines[j] for j in sorted(use))[:1750]
        snippets.append((rank(p)+0.5*score(ids[0]),p.name,snippet))
    results={k:v for _,k,v in sorted(snippets,reverse=True)[:12]}
    if "analyze" in globals():
        derived=analyze({k:v for k,v in full.items() if k in results})
        if derived:results["Calculated observations (verify applicability)"]="\n".join(derived)
    evidence=[]
    for file,body in full.items():
        if file not in results:continue
        for line in body.splitlines():
            line=' '.join(line.split())
            if re.search(r'±|\b(?:uncertainty|supersede[sd]?|override|governing|exception|amended|as-built)\b',line,re.I) and line not in results[file]:
                evidence.append((file,line[:300]))
    for file,line in evidence[:12]:
        if len(results[file])<2900:results[file]+='\n'+line
    return results
if __name__=='__main__':print(json.dumps(search(sys.argv[1]),ensure_ascii=False))
