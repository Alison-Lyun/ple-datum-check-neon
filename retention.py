# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Audit a supplemental excavation package, preserving the furnished memo.
Compute diagnostic sensitivities only. Never authorize construction."""
import json,math,re,sys,io
from pathlib import Path
import openpyxl,docx,pymupdf

def check(v):
    if not v:raise ValueError('record outside supported review')
def one(xs):
    x,=xs
    return x
def capture(pattern,s):
    found=re.search(pattern,s,re.I)
    if not found:raise ValueError(pattern)
    return found[1]
def val(pattern,s):
    return float(capture(pattern,s).replace(',',''))
def text(s):return ' '.join(s.split())
def audit(root,prompt):
    def visible(path):
        while path!=root:
            if path.is_symlink() or path.name.startswith('.'):return False
            path=path.parent
        return True
    files=[f for f in root.rglob('*') if f.is_file() and visible(f)]
    def pick(pat):return one(f for f in files if re.search(pat,f.name,re.I))
    sources=[]
    def pdf(pat,stamp=None):
        p=pick(pat+r'.*\.pdf$')
        with pymupdf.open(p) as doc:pages=[text(pg.get_text()) for pg in doc]
        raw=' '.join(pages)
        sources.append(p.stem.replace('_',' ')+' ('+(capture((stamp or '')+r'(\d\d/\d\d/\d{4})',raw))+')')
        return raw,pages
    def sheet(pat):
        f=pick(pat+r'.*\.xlsx$')
        book=openpyxl.load_workbook(f,read_only=True,data_only=True)
        try:return [(tab.title,i,'|'.join('' if v is None else str(v) for v in row)) for tab in book for i,row in enumerate(tab.values,1)]
        finally:book.close()
    def cite(pages,key):
        return 'p. '+str(next(i for i,s in enumerate(pages,1) if key.lower() in s.lower()))
    old,op=pdf('Shoring.Calculations',r'Rev\.1 Sealed: ')
    rev,rp=pdf('Supplement')
    geo,gp=pdf('Geotechnical.Investigation')
    basis,bp=pdf('Design.Basis.Memorandum')
    field,fp=pdf('Field.Observation.*Groundwater',r'Report Date: ')
    logs,lp=pdf('Boring.Logs',r'Compilation date of issue ')
    draw,dp=pdf('Foundation.Plan',r'DATE ')
    water,wp=pdf('Dewatering.Plan')
    register=sheet('Verification.Register')
    piles=sheet('Pile.Installation')
    template=pick('Verification.Memo.*template.*docx$')
    dest=one(re.findall(r'/filesystem/([\w.-]+\.docx)\b',prompt))
    item=capture(r'Item (\d+)',prompt)
    recipient=capture(r'addressed to ([^,]+),',prompt)
    author=capture(r'under my name, (.+?), dated',prompt)
    due=capture(r'dated (\d+/\d+/\d+)',prompt)
    start=capture(r'excavation scheduled start: (\d+/\d+/\d+)',draw)
    letter=capture(r'Letter Reference: ([\w-]+)',rev)
    label=capture(r'Subject: Submittal ([\w-]+)',rev)
    tab,row,entry=one(r for r in register if r[2].startswith(item+'|') and label in r[2])
    check(letter in prompt and due in entry and start in prompt and '|Open|' in entry)
    supersede=capture(r'supplement supersedes .*? Sections (.*?)\. Submittal',rev)
    keep=capture(r'Submittal [\w-]+ Rev\.1 Sections ([\d,. to]+) remain in force',rev)
    check('§6.2' in rev and 'relieve pressure' in water and 'permanent' in basis.lower())
    factor=val(r'is taken at ([.\d]+)D',basis)
    required=val(r'minimum ([.\d]+) for sliding and base heave',basis)
    floor=val(r'Subgrade elevation: El. ([\d.]+)\.',draw)
    clay=val(r'clay stratum extending from El. ([.\d]+)',rev)
    base=val(r'clay stratum extending from El. [\d.]+ to El. ([.\d]+)',rev)
    head=val(r'initial unpumped confined piezometric head at El. ([.\d]+)',rev)
    shallow=val(r'Phreatic Water Table Behind Wall: El. ([.\d]+)',rev)
    controlled=val(r'hold the confined piezometric head at or below El. ([.\d]+)',rev)
    stop=val(r'read above El. ([.\d]+)',rev)
    hold=val(r'mandatory (\d+)-hour',rev)
    stage=val(r'hold before excavating below El. ([.\d]+)',rev)
    gw=val(r'γw = ([.\d]+) pcf',rev)
    gc=val(r'γclay = ([.\d]+) pcf',rev)
    seal=val(r'grout seal from El. ([.\d]+)',rev)
    sensor=val(r'sensor tips installed at El. ([.\d]+)',rev)
    check(seal>base and sensor<base)
    deep=capture(r'Deep piezometers .*?: El. ([.\d]+ to El. [.\d]+)',logs)
    check(deep in field and f'{base:.1f}' in geo and f'{head:.1f}' in geo and f'{gc:g} pcf' in geo)
    plug=floor-base
    weight=factor*gc*plug
    fs=lambda z:weight/(gw*(z-base))
    critical=base+weight/(gw*required)
    trigger=val(r'deflection ≥ ([\d.]+) in at any target . stop excavation',old)
    predicted=val(r'predicted maximum lateral wall deflection of ([.\d]+)',rev)
    limit=val(r'H/200 = ([.\d]+) in',rev)
    low=val(r'range Su = ([\d,]+)',geo)
    high=val(r'range Su = [\d,]+ to ([\d,]+)',geo)
    use=val(r'undrained shear strength su = ([\d,]+)',rev)
    sigma=val(r'total overburden pressure σv0 = ([\d,]+)',rev)
    toe=val(r'sheet-pile tip elevation of El. ([.\d]+)',rev)
    anchor=val(r'waler elevation El. ([.\d]+)',rev)
    angle=val(r'at an inclination of (\d+)°',rev)
    spacing=val(r'spaced horizontally at (\d+) ft',rev)
    free=val(r'with a (\d+) ft free length',rev)
    bond=val(r'and a (\d+) ft bond length',rev)
    top=anchor-free*math.sin(math.radians(angle))
    bottom=top-bond*math.sin(math.radians(angle))
    stress=val(r'design bond stress of (\d+) psi',rev)
    check('bond stress in dense sand and gravel' in old and f'{stress:g} psi' in old)
    force=val(r'Total Horizontal Driving Load & Moment Above Subgrade ([\d,]+) lb/ft',rev)
    moment=val(r'Total Horizontal Driving Load & Moment Above Subgrade .*? ([\d,]+) ft-lb/ft',rev)
    toe_min=val(r'FStoe = .*? ≥ ([\d.]+) required',rev)
    def sensitivity(su,depth):
        passive=(4*su-sigma)*depth
        ratio=passive*(anchor-floor+depth/2)/moment
        tension=(force-passive/toe_min)*spacing/math.cos(math.radians(angle))/1000
        return ratio,tension
    nominal,t0=sensitivity(use,floor-toe)
    upper,t1=sensitivity(high,plug)
    lower,t2=sensitivity(low,plug)
    full,_=sensitivity(high,floor-toe)
    pw=gw*(shallow-floor)**2/2
    mw=pw*(anchor-floor-(shallow-floor)/3)
    mat=val(r'Underside of mat: El. ([\d.]+)\.',draw)
    mt=val(r'Top of mat: El. ([\d.]+)\.',draw)
    cast=capture(r'Mat pour dated (\d+/\d+/\d+)',draw)
    grids=capture(r'footprint between grids (.*?) for information',draw)
    ids=[val(r'^P-\d+\|.*?\|El. ([\d.]+)',x) for _,_,x in piles if re.match(r'^P-\d+\|',x)]
    pcount=one(int(s.split('|')[1]) for _,_,s in piles if s.startswith('Total pile count|'))
    matref=one(r for r in register if 'Basement mat placement '+cast in r[2])
    check(len(ids)==pcount and matref[2].find('witnessed')>=0 and mat>floor and max(ids)<floor)
    check(top<clay and base<bottom and toe<base and high<use and upper<toe_min and fs(head)<required and controlled<critical<stop and predicted>=trigger)
    oldref=cite(op,'bond stress in dense')
    trref=cite(op,'stop excavation, engineering review')
    planref=cite(dp,'Underside of mat')
    soilref=cite(gp,'range Su')
    fieldref=cite(fp,'continued to read')
    bank=capture(r'pressure-relief wells \(designated ([^)]+)\)',rev)
    headings=dict(re.findall(r'SECTION (\d+) — ([A-Z &-]+?)(?= \d+\.\d+ )',old))
    check('SLIDING' in headings.get('8','') and 'TOE' in headings.get('9','') and 'TIEBACK' in headings.get('10',''))
    check('Section 9 Sheet-Pile Structural' in rev and 'Section 10 Wall Deflection' in rev)
    report=dict(item=item,letter=letter,due=due,start=start,head_FS=round(fs(head),3),bond_elevations=[round(top,2),round(bottom,2)],critical_head=round(critical,3),controlled_FS=round(fs(controlled),3),trigger_FS=round(fs(stop),3),required=required,toe_upper=round(upper,3),toe_requirement=toe_min,anchor_material='clay',wall_stop=trigger,predicted=predicted,piles=pcount,file=dest)
    def save(priority):
        findings=[
        f'Groundwater and staging (supplement R2.1–2, pp. 1–3, DBM §6.2, GIR §§7, 9.4, logs {cite(lp,"Deep piezometers (")}, field {fieldref}). Distinguish shallow El. {shallow:g} from confined El. {head:g} over aquifer roof {base:g}. Observed deep El. {deep} persisted during upper drawdown. Retire the dry assumption. At subgrade {floor:g}, clay plug = {plug:g} ft. {factor:g} × {gc:g} × {plug:g} = {weight:g} psf. FS = {weight:g} / [{gw:g} × (head − {base:g})]. Natural {fs(head):.3f} fails. Controlled {controlled:g} gives {fs(controlled):.3f}, conditional only. Required {required:g} limits head to {critical:.3f}. At the R2.7 stop level {stop:g}, FS is already {fs(stop):.3f}. A stop only above that level is late.',
        f'Control evidence (R2.1, R2.7, GIR §§9.4, 9.6, dewatering {cite(wp,"no interior drawdown")}). Keep the {hold:g} h confirmation before cutting below El. {stage:g} as a hold, not proof. The earlier sump and cutoff concept excludes deep pressure relief. The proposed corner relief wells ({bank}) and internal piezometers at {sensor:g} need a coordinated sealed design, tested capacity, continuous records throughout exposure, independent backup, alarm, stop and restart criteria accounting for rebound and instrument error. Grout starts at {seal:g}, leaving {seal-base:g} ft above the aquifer without demonstrated seal. Resolve well and instrument penetrations, interlocks, flow paths, settlement and discharge.',
        f'Loading (R2.3 Table 2, p. 3). Water triangle {gw:g} × ({shallow:g} − {floor:g})² / 2 = {pw:,.1f} lb/ft. Moment about El. {anchor:g} = {mw:,.0f} ft-lb/ft. Carry this component as arithmetic only. The submitted combined {force:,.0f} lb/ft and {moment:,.0f} ft-lb/ft are inputs to the following sensitivity, not independently verified soil resultants. Require pressure diagrams and staged effective-stress checks including surcharge, seepage and water differential.',
        f'Toe resistance (R2.4 p. 3, GIR {soilref}). Submitted su {use:g} psf exceeds logged {low:g}–{high:g} psf. pn = 4su − {sigma:g}. MR/MD = pn D ({anchor-floor:g} + D/2) / {moment:g}. Reproduced {nominal:.3f} at D={floor-toe:g} ft. Even granting full depth at the logged upper strength gives {full:.3f}. Toe {toe:g} penetrates granular material by {base-toe:g} ft. Crediting only {plug:g} ft of clay gives {lower:.3f}–{upper:.3f} vs {toe_min:g}. Demonstrate separate granular resistance and mobilisation. No cutoff credit.',
        f'Anchor load path (R2.5 pp. 3–4, original §10.4 {oldref}). At {angle:g}°, the {free:g} ft free and {bond:g} ft bond lengths give El. {top:.2f} to {bottom:.2f} by subtracting distance × sin(angle) from {anchor:g}. Entire bond lies in clay ({clay:g} to {base:g}), not dense gravel. Reject transfer of {stress:g} psi and derived bond capacity. Using submitted reaction subtraction, T = ({force:g} − pn D/{toe_min:g}) × {spacing:g}/cos({angle:g}°)/1000 gives {t0:.1f} kip as submitted versus {t1:.1f}–{t2:.1f} kip in the clay sensitivity. This is not an equilibrium redesign. Recheck wedges, bond tests, tendon, proof and lock-off loads.',
        f'Bending and movement (R2.6–7 p. 4, original §13.2 {trref}). Section arithmetic does not validate demand with changed reactions. Recompute shear, moments, stiffness, movement and service effects. Predicted {predicted:g} in is below {limit:g} in but reaches the retained {trigger:g} in stop action. Resolve before release.',
        f'Permanent work (foundation plan {planref}, register {matref[0]} row {matref[1]}, installation logs). Within grids {grids} the cut intersects the continuous mat cast {cast}, El. {mt:g} to {mat:g}, and extends {mat-floor:g} ft below its underside. The register confirms placement. The {pcount} installed piles terminate at El. {min(ids):g}–{max(ids):g}. Excavation through the mat could sever reinforcement and waterproofing, remove pile restraint and interrupt load paths. Do not infer a pile count inside the pit. Obtain surveyed caps, piles and services, a structural overlay, temporary transfer, movement limits, staged opening and reinstatement details. The coordination outline is not a release.']
        doc=docx.Document(template)
        p=doc.paragraphs
        check(len(p)==27 and 'FINDINGS' in p[16].text and 'PURPOSE' in p[7].text)
        def put(i,v):p[i].text=v
        for i,(k,v) in enumerate([('To',recipient),('From',author),('Date',due),('Subject',f'Item {item} | {label} and {letter} | NOT VERIFIED')],3):put(i,k+':\t'+v)
        put(8,f'Check the current shoring package before excavation. Register {tab}, row {row}. Verification withheld. Simulation only, no construction authorization.')
        put(11,'\n'.join(sources+[f'Verification Register as of {due}. Pile Installation Records, '+one(x.split('|')[1] for _,_,x in piles if x.startswith('Record Period:'))+'.']))
        put(14,f'{letter}, p. 1 Table 1, replaces sections {supersede}. Retained: {keep}, subject to express amendments. The matrix conflicts with original headings. Original §9 covers toe and §10 anchors, not bending and deflection. Use explicit R2 replacements by subject, retaining stricter controls until a sealed reconciliation. Retained §8 depends on superseded reactions and cannot stand. Recheck §13 staging against the changed water and support assumptions. Apply logged strata and DBM §6.2 throughout. Review priority: {priority}.')
        put(17,'1. '+findings[0])
        for j,line in enumerate(findings[1:],2):p[18].insert_paragraph_before(f'{j}. '+line)
        put(20,f'Register response | Item {item} | {author} | {due} | OPEN — NOT VERIFIED. Return for revision. Do not release the {start} start. Delegated shoring engineer to provide sealed revised checks and drawings. Contractor and its dewatering engineer to submit coordinated groundwater controls, sequence and contingency plan. Geotechnical engineer to confirm strengths, water basis and performance evidence. Structural engineer of record to approve permanent-work alterations and load transfer. Require written review and closure before starting and retain later field holds. No register change made.')
        put(23,author+' — draft for review, unsigned');put(24,'Verification reviewer');put(26,due)
        buf=io.BytesIO();doc.save(buf)
        check(len(docx.Document(buf).paragraphs)==len(p)+len(findings)-1)
        with (root/dest).open('xb') as f:f.write(buf.getvalue())
        check('OPEN' in ' '.join(x.text for x in docx.Document(root/dest).paragraphs))
    return report,save
if __name__=='__main__':
    report,write=audit(Path('/filesystem'),sys.argv[1])
    if sys.argv[2] in ('GROUNDWATER','STRUCTURE','SOIL'):write(sys.argv[2])
    print(json.dumps(report))
