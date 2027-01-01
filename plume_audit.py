# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Check plume indices from the reporting grid, heat input and documented site envelope."""
from pathlib import Path
import re,sys,io,math,json
from docx import Document
from docx.shared import Inches,Pt
import pymupdf
def one(seq):
    v,=seq
    return v
def need(cond):
    if not cond:raise ValueError('Record mismatch')
def take(rx,s):
    return one(set(re.findall(rx,s,re.I)))
def clean(s):return ' '.join(s.split())
def classify(index,lower,upper,energy,minimum):
    need(0<lower<upper and index>0 and 0<=energy<=100 and 0<=minimum<=100)
    band='within band' if lower<=index<=upper else 'below band' if index<lower else 'above band'
    energy_ok=energy>=minimum
    options=(['grid'] if band=='within band' else [])+(['energy'] if energy_ok else [])
    return band,energy_ok,' and '.join(options) or 'neither'

def audit(folder,prompt):
    name=take(r'/filesystem/([\w.-]+\.docx)\b',prompt)
    job=take(r'([A-Za-z][A-Za-z0-9]*-\d+(?:-\d+)*)(?!\d)',name)
    def only(pat):
        return one(f for f in folder.rglob(pat) if not any(p.is_symlink() for p in [f,*f.parents]) and f.stat().st_size<=8000000)
    source=only(job+'*report*.docx')
    std=only('*QA*Verification*Standard*.pdf')
    study=only('*grid*study*.txt')
    met=only('*site*met*.csv')
    with pymupdf.open(std) as p:qa=clean(' '.join(z.get_text() for z in p))
    report=Document(source)
    main=clean(' '.join(p.text for p in report.paragraphs))
    raw=clean(study.read_text())
    site=met.read_text()
    need(job in raw and job in str(met) and job in str(study))
    rows=[[clean(c.text) for c in r.cells] for t in report.tables for r in t.rows]
    def cell(key):return one(row[1] for row in rows if re.search(key,row[0],re.I) and len(row)==2)
    need(all(s in qa for s in ['either alone is acceptable','buoyancy-dominated region','time-average','ten or more puffing cycles','in the Verification section itself']))
    lo,hi=map(float,take(r'fall in the band ([\d.]+) to ([\d.]+)\.',qa))
    required=float(take(r'kinetic energy shall be at least (\d+)%',qa))
    grid=take(r'the (\w+) grid \(background dx = [\d.]+ m\) is retained as the reporting grid',main)
    label,bg,count,peak,velocity,period=one(r for r in rows if r[0].lower()==grid.lower())
    bg,period=float(bg),float(period)
    block=one(b for b in raw.split('Solver summary : ') if b.lower().startswith(grid.lower()+' grid '))
    need(int(count.replace(',',''))==int(take(r'Cells : ([\d ]+) Peak',block).replace(' ','')))
    need(float(take(r'background dx = ([\d.]+) m',block))==bg and float(take(r'T_peak = ([\d.]+) K',block))==float(peak))
    need(float(take(r'Puffing period recovered : ([\d.]+) s',block))==period)
    q=float(take(r'([\d.]+) MW total HRR',block))
    need(float(take(r'([\d.]+) MW',cell(r'sub-domain total HRR')))==q)
    scale=float(take(r'([\d.]+) m',cell('characteristic diameter')))
    ratio=float(take(r'z = ([\d.]+) D\* above source top',block))
    pope=float(take(r'k_res/\(k_res\+k_sgs\) = ([\d.]+)',block))*100
    need(abs(float(cell('Pope resolved').strip('%'))-pope)<.05)
    rho,cp,T,g=map(float,take(r'rho_inf = ([\d.]+) kg/m3, cp = ([\d.]+) J/\(kg K\), T_inf = ([\d.]+) K, g = ([\d.]+) m/s2',raw))
    levels=take(r'carries (\w+) additional .*?refinement levels above background',main)
    need(levels+' additional snappy refinement levels' in raw)
    n={'zero':0,'one':1,'two':2,'three':3}[levels]
    dx=bg/2**n
    tmin,tmax=map(float,take(r'Ambient temperature \(design\): ([\d.]+)-([\d.]+) degC',site))
    need(list(map(float,re.findall(r'\d+(?:\.\d+)?',cell('Ambient temperature'))))==[tmin,tmax])
    need(min(rho,cp,T,g,bg,q,dx,period)>0 and tmin<tmax)
    D=(q*1e6/(rho*cp*T*math.sqrt(g)))**.4
    need(scale>0 and ratio>0)
    band,energy_ok,route=classify(D/dx,lo,hi,pope,required)
    reported=classify(scale/dx,lo,hi,pope,required)[0]
    conclusion={'above band':'Excess resolution relative to the efficiency limit. Adding cells increases the ratio further.', 'below band':'Insufficient local resolution. Check refinement before relying on the mesh.', 'within band':'Grid criterion numerically satisfied. Confirm the actual local cell sizes.'}[band]
    energy_status='meets threshold' if energy_ok else 'falls below threshold'
    trend=[(float(r[1]),float(r[3])) for r in rows if len(r)==6 and r[1].replace('.','',1).isdigit() and r[3].replace('.','',1).isdigit()]
    peaks=[v for _,v in sorted(trend)]
    oscillation='The peak trend reverses under refinement.' if any((b-a)*(c-b)<0 for a,b,c in zip(peaks,peaks[1:],peaks[2:])) else 'Check peak convergence separately.'
    need('Appendix C' in main and 'reporting grid' in main and 'twenty puffing cycles' in main)
    production=take(r'bringing the fine-grid cell count to ([\d,]+)',main)
    study_dx=take(r'(?:Fine|Medium|Coarse) grid cell size dx = ([\d.]+) m',raw)
    need(float(study_dx)==bg and 'fluid-only' in main and 'Pope' in main)
    nameplate=lambda t:D*(T/(t+273.15))**.4
    cold,hot=nameplate(tmin),nameplate(tmax)
    sensitivity=' / '.join(classify(v/dx,lo,hi,pope,required)[0] for v in (cold,hot))
    spread=100*(scale/D-1)
    return dict(band=band,route=route,output=name,job=job,probe=ratio*scale,diameter=D,edge=dx,index=D/dx,pope=pope,sections=[
       ('OPEN  /  Hold resolution sign-off',f'{label} is the reporting grid. D*/Δ = {D/dx:.2f} against {lo:g}–{hi:g}, {band}. {conclusion} Numerical acceptance paths: {route}. Sign-off requires evidence of applicability. No new run performed.'),
       ('Which grid governs',f'Report and Appendix C, {study.name}, {label} solver summary: {count} fluid-only cells, {peak} K and {velocity} m/s. Do not substitute the {production}-cell conjugate production mesh. The {bg:g} m background is refined {n} times across the source cylinder. Each level halves the edge, giving Δ = {bg:g}/2^{n} = {dx:g} m. This is the nominal local edge. Check actual coverage through the buoyant zone before treating it as representative.'),
       ('Recalculation',f'Using {q:g} MW total over the modeled segment, D* = [Q/(ρ cp T √g)]^(2/5) = [{q*1e6:,.0f} W / ({rho:g} kg/m³ × {cp:g} J/kg/K × {T:g} K × √{g:g} m^0.5/s)]^0.4 = {D:.4f} m. Appendix C gives {scale:g} m ({spread:+.2f}% vs recomputation). Using that value gives {scale/bg:.2f} on background but {scale/dx:.2f} locally ({reported}). Recomputed background ratio {D/bg:.2f} excludes refinement. Reconcile source precision. The band corresponds to {D/hi:.3f}–{D/lo:.3f} m.'),
       ('Independent acceptance route',f'QA permits either test. Check whether the intended use requires both. Pope k_res/(k_res+k_sgs) = {pope:g}% versus ≥{required:g}%. Energy fraction {energy_status}. {oscillation} Mesh quality, non-monotonic comparisons and a GCI cannot stand in for LES evidence.'),
       ('Location and averaging',f'Axis probe at {ratio:g} D* above source top implies {ratio*scale:.3f} m using the report or {ratio*D:.3f} m recomputed. It is nominally in the plume core. No refinement-cylinder height or local probe-cell ID in the study proves co-location. Verify the physical coordinate against zone extents and cell IDs. The sampled interval and reported twenty-cycle temperature/velocity statistics do not establish the Pope averaging interval. At {period:g} s per cycle, ten cycles need {10*period:g} s. Require the actual statistically converged window, timestamps, resolved and subgrid means and location. A single sample time is insufficient.'),
       ('Site sensitivity',f'{met.name}, design envelope: {tmin:g}–{tmax:g} °C ({tmin+273.15:g}–{tmax+273.15:g} K), compared with reference {T-273.15:g} °C. Fixed ρ, cp and Q give D* {cold:.3f} to {hot:.3f} m, index {cold/dx:.2f} to {hot/dx:.2f}. This isolates temperature only. At fixed pressure for ideal dry air, ρT = p/R, so the temperature effect cancels. Lower site pressure increases D* as p^−0.4. Confirm actual site pressure, humidity and consistent density before assigning a site value. Endpoint checks: {sensitivity}.'),
       ('Close-out',f'Move D*, Δ, ratio, Pope %, probe and averaging interval into the Verification body as required by QA. Appendix C alone is insufficient. Ask the reviewer to assess the available paths ({route}) and document any departures for this end use. Otherwise hold for evidence on an appropriate grid and escalate unresolved exceptions before release. Sources: {source.name}, {std.name}, {study.name}, {met.name}.')])
def render(folder,d,priority):
    doc=Document()
    doc.core_properties.author='Datum Check'
    sec=doc.sections[0]
    sec.top_margin=sec.bottom_margin=Inches(.58)
    doc.styles['Normal'].font.size=Pt(10)
    doc.add_heading(d['job']+'  /  LES resolution review',0)
    sections=d['sections'][:]
    if priority=='ENERGY':sections.insert(1,sections.pop(3))
    for a,b in sections:
        doc.add_heading(a,2)
        doc.add_paragraph(b)
    buf=io.BytesIO();doc.save(buf)
    target=folder/d['output']
    with target.open('xb') as f:f.write(buf.getvalue())
    text=' '.join(x.text for x in Document(target).paragraphs)
    need(all(v in text for k,v in sections))
if __name__=='__main__':
    folder=Path('/filesystem')
    d=audit(folder,sys.argv[1])
    if sys.argv[2]!='READ':render(folder,d,sys.argv[2])
    del d['sections']
    print(json.dumps(d))
