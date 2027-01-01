# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Index PDF view rectangles, split callout bubbles and authenticated markups."""
import re,json,math,datetime as dt,itertools,openpyxl,pymupdf as pdf
import warnings
warnings.filterwarnings("ignore",message="Annot.rect: using annot bounds.*",category=UserWarning)
import xml.etree.ElementTree as ET
from collections import defaultdict

def records(path):
    with path.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))

def read_plan(path,index):
    refs=defaultdict(set)
    annotations={}
    for f in path.glob('*.pdf'):
        sn=f.stem.split('_')[-1]
        if sn not in index:continue
        with pdf.open(f) as doc:
            page=doc[0]
            text=page.get_text()
            shapes=page.get_drawings()
            words=[((x+u)/2,(y+v)/2,t) for x,y,u,v,t,*_ in page.get_text('words')]
            def inside(box):
                return [t for x,y,t in words if (x,y) in box]
            views={}
            for shape in shapes:
                box=shape['rect']
                if shape['items'][0][0]!='re' or box.width<page.rect.width*.14 or box.width>page.rect.width*.9 or box.height<120:continue
                ids=inside(pdf.Rect(box.x0,box.y1,box.x0+32,box.y1+32))
                if ids:views[ids[0]]=box
            def locate(box):
                c=(box.tl+box.br)*.5
                return next((k for k,v in views.items() if c in v),'')
            for shape in shapes:
                box=shape['rect']
                if shape['items'][0][0]!='c' or not locate(box):continue
                parts=inside(box)
                if len(parts)==2 and parts[1] in index:
                    refs[parts[1],parts[0]].add((sn,locate(box)))
            history=text.split('REVISION (ISSUE) BLOCK')[-1].split('OWNER')[0].split('DATE')[-1]
            defects=[]
            def field(key):
                m=re.search(key+r' *(\w+)',text)
                return m[1] if m else ''
            checker=field('CHECKED BY:')
            for which,key in [('DES','DESIGNED'),('DRW','DRAWN')]:
                if checker and checker==field(key+' BY:'):defects.append('CHK_EQUALS_'+which)
            seal=field('REGISTERED PROFESSIONAL -')
            if sn[0] not in 'G' and seal and seal[0]!=sn[0]:defects.append('SEAL_DISCIPLINE_MISMATCH')
            index[sn].update(views=views,history=len(history.strip().splitlines())//3,defects=defects)
            for a in page.annots():
                rgb=a.colors.get('stroke')
                if not rgb or len(rgb)!=3:continue
                kind=['DELETION','ADDITION','CLARIFICATION'][rgb.index(max(rgb))]
                # The painted extent may exclude stroke margins. Use the stored
                # PDF rectangle in page units for both position and cost.
                tag,value=doc.xref_get_key(a.xref,'Rect')
                if tag!='array':raise ValueError('No annotation box')
                coords=[float(v) for v in value.strip('[]').split()]
                if len(coords)!=4 or not all(map(math.isfinite,coords)):raise ValueError('Invalid rectangle')
                box=pdf.Rect(*coords).normalize()*page.transformation_matrix
                if box.is_empty or box.is_infinite:raise ValueError('Empty markup')
                annotations[a.info['id']]=(sn,locate(box),a.info,kind,box.get_area()/(72**2))
    return annotations,refs

def evaluate_log(folder,log,index,marks,refs,advertised=False):
    roster={a['NAME']:a for a in records(folder/'reviewer_roster.csv')}
    obsolete=set()
    for old in (folder.parent/'drawings'/'superseded').glob('*.pdf'):
        with pdf.open(old) as doc:
            for pg in doc:
                obsolete.update(a.info['id'] for a in pg.annots())
    closed=' '.join(r['CHECKLIST_ITEM'] for r in records(folder/('review_checklist_'+log.get('package')+'.csv')) if r['RESULT']=='CLOSED')
    for row in log.findall('comment'):
        sn,view,info,kind,area=marks.get(row.get('markup_ref'),('','',{},'NONE',0))
        who=row.findtext('author')
        action=row.findtext('probable_action') or ''
        reason=''
        if not sn and row.get('markup_ref') in obsolete:reason='Superseded sheet from a prior issue, not the current drawing'
        elif not sn:reason='Missing corresponding markup on current issue drawings'
        elif who not in roster:reason='Unknown author absent from the reviewer roster'
        elif not info['creationDate']:reason='Missing date and timestamp on the PDF annotation'
        elif row.get('id') in closed:reason='Already closed and elevated in previous review without reopening'
        elif who!=info['title']:reason='Annotation author conflicts with the submitted record'
        elif not roster[who]['REGISTRATION_NO'] or not roster[who]['REGISTRATION_FIELD']:
            reason='No professional registration on record for this author'
        elif roster[who]['REGISTRATION_FIELD'][0]!=index[sn]['DISCIPLINE_DESIGNATOR'][0]:
            reason='Registration field outside the discipline of this sheet: '+roster[who]['REGISTRATION_FIELD']+' vs '+index[sn]['DISCIPLINE_DESIGNATOR']
        elif not all(row.findtext(k) for k in ('basis_for_concern','review_concern','significance','probable_action')):reason='Incomplete four part review comment'
        queue=[(sn,view)]
        seen=set(queue)
        for v in queue:
            for other in refs[v]-seen:
                seen.add(other)
                queue.append(other)
        changed={sn}
        if not reason and re.search('additional .*sheet',action,re.I):
            typ=next(t for word,t in [('large-scale','4'),('detail','5'),('elevation','2'),('section','3'),('plan','1')] if word in action.lower())
            prefix=index[sn]['DISCIPLINE_DESIGNATOR']+typ
            new=next(prefix+str(i).zfill(2) for i in range(1,100) if prefix+str(i).zfill(2) not in index)
            existing=sorted(k for k in index if re.fullmatch(re.escape(prefix)+r'\d{2}',k))
            if advertised and existing:
                new=next(existing[-1]+letter for letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' if existing[-1]+letter not in index)
            index[new]=dict(SHEET_NAME=info['content'].removeprefix('ADD '),DISCIPLINE_DESIGNATOR=prefix[:-1],CURRENT_REVISION='',history=0,views={},defects=[],added=True)
            changed.add(new)
        yield dict(id=row.get('id'),who=who,level=row.findtext('significance'),reason=reason,optional=not reason and action.lower().startswith('consider'),sn=sn,view=view,kind=kind,area=area,changed=changed,impacted={x for x,_ in seen}-changed,action=action)
