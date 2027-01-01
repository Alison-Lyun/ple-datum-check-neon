# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Cross-check a broad-crested emergency weir against a routed storage table."""
import re,sys,io,json
from pathlib import Path
from decimal import Decimal as D
import openpyxl,pymupdf,docx
from docx.shared import Pt, Inches

def ensure(flag):
    if not flag:raise ValueError("Cannot reconcile drainage evidence")
def one(seq):
    element,=seq
    return element
def capture(text,rx):
    return one(set(re.findall(rx,text,re.I)))
def decimal(n):return D(str(n).replace(',',''))
def unique_doc(root,glob):
    p=one(f for f in root.rglob(glob) if f.is_file() and not any(x.is_symlink() for x in [f,*f.parents]))
    ensure(p.stat().st_size<=32*1024*1024)
    return p
def pages(root,glob):
    f=unique_doc(root,glob)
    with pymupdf.open(f) as pdf:
        return {i+1:' '.join(s.get_text().split()) for i,s in enumerate(pdf)}
def page(d,match):
    return one((n,t) for n,t in d.items() if re.search(match,t,re.I))
def row(root,glob,pattern):
    wb=openpyxl.load_workbook(unique_doc(root,glob),data_only=True)
    return one((s.title,n,r) for s in wb for n,r in enumerate(s.values,1) if re.search(pattern,str(r),re.I))
def gaps(water,crest,berm):
    ensure(berm>crest>water)
    return crest-water,berm-crest,berm-water
def audit(root,prompt):
    output=capture(prompt,r'/filesystem/([\w-]+\.docx)\b')
    recipient=capture(prompt,r'memo to ([\w -]+?) for my signature')
    date=capture(prompt,r'dated (\d\d?/\d\d?/\d{4})')
    sheet=capture(prompt,r'spillway on ([A-Z]-\d+)')
    plans=pages(root,'*Improvement*Plans*.pdf')
    dp,detail=page(plans,r'Detail . Emergency Spillway')
    np,notes=page(plans,r'Basin Notes')
    tp,table=page(plans,r'Storage Summary Table Storage volume')
    mp,master=page(pages(root,'*Master*Drainage*pdf'),r'D-2\. .*Stage / Storage')
    approval=pages(root,'*Acceptance*Letter*.pdf')
    ap,letter=page(approval,r'Amendments\.')
    study,revision,accepted=capture(notes,r'accepted (Master Drainage Study . [^(]+) \([^)]+\), Table 4-1, (Revision \d+ dated \w+ \d+), accepted by the .+? District (\d+/\d+/\d+)')
    ensure(revision in ' '.join(approval.values()))
    ensure('east berm' in detail and 'compacted fill' in detail and 'downstream' in detail.lower())
    pp,previous=page(pages(root,'*Ph2*Comments*.pdf'),r'Freeboard shall be a minimum')
    rp,review=page(pages(root,'*1stReview*Comments*.pdf'),r'provide sizing calculations, spillway')
    code=capture(review,r'([A-Z]-\d+) The emergency spillway')
    ensure(code in prompt and 'Hydrologic Criteria' in review and 'Broad-crested weir' in detail)
    qa,qn,check=row(root,'*QAQC*Checklist*.xlsx',r'Weir crest details')
    ensure(check[2]==sheet and 'matches' in check[4])
    tab,hn,hgl=row(root,'*StormDrain*HGL*.xlsx',r'Line \w+ end at basin \(top of berm\)')
    _,_,sensitivity=row(root,'*StormDrain*HGL*.xlsx',r'Sensitivity note')
    _,_,junction=row(root,'*StormDrain*HGL*.xlsx',r'CCRFCD minimum freeboard criterion.{1,24}ft at junction structures')
    minimum=decimal(capture(previous,r'Freeboard shall be a minimum of ([.\d]+) ft'))
    junction_min=decimal(capture(str(junction[1]),r'([.\d]+) ft'))
    crest,claimed=capture(detail,r'Weir crest elevation ([\d,.]+). \(([\d.]+). above')
    crest=decimal(crest)
    stated=capture(notes,r'Emergency spillway crest set at [\d,.]+.\s*, ([.\d]+). above')
    water,berm,shown=capture(notes,r'Freeboard between the [\d-]+year water surface \(([\d,.]+).\) and the top of berm \(([\d,.]+).\) is ([.\d]+)')
    water,berm=map(decimal,(water,berm))
    separation,head,free=gaps(water,crest,berm)
    shown_crest,shown_gap=capture(notes,r'Emergency spillway crest set at ([\d,.]+).[^•]+?([\d.]+). below the top')
    ensure(decimal(shown_crest)==crest and decimal(shown_gap)==head)
    ensure(decimal(shown)==free and free>=minimum and decimal(hgl[2])==berm and decimal(hgl[4])==water)
    ensure(decimal(claimed)!=separation and decimal(stated)!=separation)
    def stage(condition):
        return capture(master,r'(\d,\d{3}\.\d+) (\d+\.\d+) ([.\d]+|—) '+condition)
    low=stage('100-yr WSEL');mid=stage('Emergency spillway crest');high=stage('Top of berm')
    ensure([decimal(x[0]) for x in (low,mid,high)]==[water,crest,berm])
    for x in [low,mid,high]:ensure(x[1] in table)
    reserve=decimal(mid[1])-decimal(low[1])
    width=decimal(capture(detail,r'Weir length: ([\d.]+)'))
    flow=decimal(capture(detail,r'Weir width: ([\d.]+)'))
    block=capture(detail,r'Weir surface: ([^•]+) •')
    apron=capture(detail,r'Downstream apron: (.+?)\. •')
    route=capture(detail,r'flow spreads to (.+?\.) Detail')
    ensure('swale' in route and 'gutter' in route and 'berm' in apron)
    cap=capture(letter,r'Q100 ≤ ([.\d]+) cfs')
    acres=capture(letter,r'full ([\d.]+) acres')
    phase,inflow,outflow,storage=capture(master,r'Phase (\d+) (\d+\.\d+) (\d+\.\d+) (\d+\.\d+) Site Total')
    allocation=capture(notes,r'allocation of ([\d.]+) acre-feet')
    ensure(decimal(allocation)==decimal(storage))
    ensure(decimal(storage)==decimal(low[1]) and decimal(outflow)==decimal(low[2]))
    ensure('tributary area assumptions' in letter and 'formal amendment' in letter and 'storage-indication input' in letter)
    ensure('100-year, 24-hour' in detail and 'raised tailwater' in str(sensitivity[1]))
    ensure(decimal(capture(sensitivity[1],r'raised tailwater of ([\d,.]+) ft'))==crest)
    ensure('orifice' in detail.lower() and 'SW corner' in detail)
    ident=capture(previous,r'(G-\d+)\. Sheets [^.]+: Show the 100-year water surface elevation')
    ensure(not re.search(r'(?i)spillway (?:rating|capacity) (?:is|=) [0-9]', ' '.join(plans.values())+master))
    rise,station=capture(sensitivity[1],r'HGL rises <= ([.\d]+) ft at ([A-Z]-\d+)')
    _,storm=page(pages(root,'*Master*Drainage*pdf'),r'used for detention basin sizing')
    ensure('100-year, 6-hour' in storm and '100-year, 24-hour' in storm)
    ensure('apron' in review.lower() and 'downstream' in detail and 'spillway' in detail.lower())
    ensure('highest water surface' in sensitivity[1])
    ensure(len(block)<160 and len(apron)<280 and len(route)<220)
    sp,system=page(pages(root,'*Master*Drainage*pdf'),r'single shared outfall')
    ensure('southwest corner' in system and 'southwest corner' in letter)
    street=capture(route,r'exits at (.+?) gutter line')
    op,offsite=page(pages(root,'*Ph2*Acceptance*.pdf'),r'half-improvements, '+re.escape(street))
    status=capture(offsite,r'([A-Z]+-\d+) Collector road half-improvements, .+?curb, gutter.+? Accepted')
    road_date=capture(offsite,r'([A-Z][a-z]+ \d+, \d{4}) Mr\.')
    street_full=street.replace(' Ln.',' Lane').replace(' Blvd.',' Boulevard')
    agency=capture(offsite,r'([A-Z ]+DEPARTMENT OF PUBLIC WORKS) Development Review')
    spread=capture(review,r'([A-Z]-\d+) Provide inlet capacity calculations .+?half-street width')
    ensure(street in review and minimum>head)
    data=dict(receiving_works=street,unresolved_outfall=True,output=output,crest_gap=str(separation),available_head=str(head),berm_freeboard=str(free),detail_offset=claimed,note_offset=stated,no_exceedance_rating=True)
    def save(priority):
        doc=docx.Document()
        section=doc.sections[0];section.left_margin=section.right_margin=Inches(.85)
        section.top_margin=section.bottom_margin=Inches(.73)
        style=doc.styles['Normal'];style.font.name='Calibri';style.font.size=Pt(11)
        style.paragraph_format.space_after=Pt(7)
        def h(t):doc.add_heading(t,level=2)
        p=doc.add_paragraph
        doc.add_heading('Emergency spillway review',0)
        p(f'To {recipient}    /    {date}    /    Phase {phase}    /    {sheet}    /    For signature')
        h('Return for redesign · do not close '+code)
        p(f'{sheet} is incomplete. The emergency spillway must not discharge into the {street_full} curb and gutter as drawn. The {agency.title()} accepted the Phase 2 road half-improvements ({status}, {road_date}, p. {op}). That acceptance grants no permission for a new outlet. First review {spread} already questions gutter spread.')
        p(f'Trace the failure path on the plan. The {sheet} detail p. {dp} sends overflow over the east berm and across the apron to the {route} It bypasses the outlet control structure and the controlled southwest pipe. Delete the gutter discharge. Show a verified safe route consistent with the accepted drainage system. Confirm downstream capacity, surface rights and written agency concurrence before release.')
        h('Protect the single shared outfall')
        p(f'Master Drainage Study §5 p. {sp} and district acceptance p. {ap} allow one shared southwest outfall. Q100 ≤ {cap} cfs applies to all {acres} acres, with no separate phase entitlement. No amendment for documenting existing geometry and retaining approved routing. Adding a street outfall changes the allowance. That requires a formal amendment and district re-review before approval, as do changes to storage allocation, tributary assumptions or routing inputs.')
        h('Redline the spillway section and basin notes')
        p(f'Improvement plans {sheet} detail p. {dp} says {claimed} ft above the 100-year water surface. Basin notes p. {np} say {stated} ft. They disagree by {abs(decimal(claimed)-decimal(stated))} ft. Both are wrong. Retain the elevations and replace both offsets with {separation} ft. Dimension these three differences in section.')
        grid=doc.add_table(rows=0,cols=2);grid.style='Table Grid'
        for a,b in [('Section dimension','Elevation difference'),('Crest above 100-year WSEL',f'{crest} ft − {water} ft = {separation} ft'),('Berm above crest',f'{berm} ft − {crest} ft = {head} ft'),('Berm above 100-year WSEL',f'{berm} ft − {water} ft = {free} ft')]:
            l,r=grid.add_row().cells;l.text=a;r.text=b
        p(f'The {free} ft freeboard in the basin notes applies only at design WSEL. It does not hold once the emergency spillway operates. At onset only {head} ft remains, {minimum-head} ft below the {minimum} ft design benchmark (Phase 2 {ident}, p. {pp}). Positive head reduces it further. Check the separate exceedance criterion.')
        p(f'The storm drain {tab} row {hn}, {hgl[0]}, confirms {water} ft HGL. Its {junction_min} ft junction minimum does not govern the basin. The Inputs test at {crest} ft (rise ≤ {rise} ft at {station}) checks upstream pipes. Reject its claim that crest is a physical ceiling.')
        doc.add_page_break()
        doc.add_heading('Required engineering checks',1)
        p('Priority for the drainage lead: '+('establish the overflow hydrograph and rating.' if priority=='RATING' else 'verify the downstream route, capacity and erosion protection.'))
        h('Revised drawing requirements')
        p(f'First review {code} p. {rp} requires sizing calculations, a dimensioned spillway section and downstream erosion protection under the RFCD Hydrologic Criteria and Drainage Design Manual. QA/QC {qa} row {qn}, item {check[0]}, confirms {check[3]} is present. Matching crest elevations alone does not verify capacity.')
        p(f'Keep the accepted {study}, {revision} (district letter {accepted}), Table 4-1 and Appendix D in the basin note. Phase {phase} requires and provides {low[1]} acre-ft at {water} ft. The {sheet} table p. {tp} shows {mid[1]} acre-ft at crest and {high[1]} acre-ft at berm. Reserve to crest is {reserve} acre-ft, outside the allocation.')
        h('Withhold hydraulic approval')
        p(f'Show the {sheet} p. {dp} broad-crested weir on compacted fill, {width} ft across flow by {flow} ft along flow, with {block}. Submit an exceedance hydrograph and routing through storage with both outlet and weir ratings. The 100-year, 6-hour pipe event and 100-year, 24-hour storage event in the study do not supply the required overflow peak.')
        p(f'Appendix D p. {mp} gives {inflow} cfs phase inflow, {outflow} cfs routed release and {mid[2]} cfs total outflow at crest stage. None sizes the spillway. At zero head its own flow is zero. Check free flow Q = C L H^(3/2), using effective length L in ft, energy head H in ft and a documented C in ft^(1/2)/s for Q in cfs. The {head} ft rise to berm is not permissible design head. Check approach losses, tailwater, submergence, peak stage and residual clearance.')
        h('Apron and erosion protection')
        p(f'The {sheet} p. {dp} apron is provisional: {apron}. Dimension the plan and section. Specify thickness, gradation, grout, geotextile and bedding, cutoffs, keys and toe tie-in from calculated velocity, depth, shear, dissipation and scour. Neither apron adequacy nor overflow capacity is established.')
        p('Signature __________________________________       Date __________________')
        buf=io.BytesIO();doc.save(buf)
        path=root/output
        with path.open('xb') as f:f.write(buf.getvalue())
        checkdoc=docx.Document(path)
        ensure(len(checkdoc.tables[0].rows)==4 and str(separation) in checkdoc.tables[0].cell(1,1).text and route in ' '.join(a.text for a in checkdoc.paragraphs))
    return data,save

if __name__=='__main__':
    info,save=audit(Path('/filesystem'),sys.argv[1])
    if sys.argv[2] in ('RATING','ROUTE'):save(sys.argv[2])
    print(json.dumps(info))
