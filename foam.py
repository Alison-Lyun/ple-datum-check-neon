# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Conservative comparison of top-level OpenFOAM settings. Never execute dictionaries."""
import re
def settings(raw):
    raw=re.sub(r'/\*.*?\*/','',raw,flags=re.S)
    raw=re.sub(r'//[^\n]*','',raw)
    if re.search(r'[#\x24]',raw):return {}
    if not re.search(r'\bobject\s+controlDict\s*;',raw):return {}
    for _ in range(12):
        if '{' not in raw:break
        raw=re.sub(r'(?:\w+\s*)?\{[^{}]*\}',';',raw)
    if '{' in raw or '}' in raw:return {}
    allowed=set('application startFrom startTime stopAt endTime deltaT adjustTimeStep maxCo maxDeltaT writeControl writeInterval purgeWrite writeFormat writePrecision writeCompression timeFormat timePrecision runTimeModifiable'.split())
    values={}
    for line in raw.split(';'):
        parts=line.split()
        if not parts or parts[0] not in allowed:continue
        if len(parts)!=2 or not re.fullmatch(r'[\w.+-]+',parts[1]) or parts[0] in values:return {}
        values[parts[0]]=parts[1]
    return values
from decimal import Decimal as D,ROUND_CEILING,ROUND_FLOOR,ROUND_HALF_UP
def pick(regex,body):
    vals=set(re.findall(regex,body,re.M|re.I))
    if len(vals)!=1:raise ValueError('ambiguous or missing: '+regex)
    return vals.pop()
def hours(n):
    h,m=divmod(int(D(n).to_integral_value(rounding=ROUND_HALF_UP)),60)
    return f'{h} h {m:02d} min'
def compare_run(files,request):
    """Bind an unsteady CFD forecast to a solver log, a mesh log and a sampled grid."""
    def one(*patterns):
        keys=[k for k,v in files.items() if all(re.search(r,v,re.I|re.M) for r in patterns)]
        if len(keys)!=1:raise ValueError('ambiguous source '+str(patterns)+str(keys))
        return keys[0],files[keys[0]]
    def compact(v):return ' '.join(v.replace('//',' ').split())
    src,standard=one('adjustTimeStep','samples per','puffing')
    scope,sc=one(r'D_char\s*=',r'case matrix')
    log,run=one('nProcs','Wall clock','residual','SIMPLE')
    mesh,build=one(r'checkMesh',r'production mesh',r'cells',r'Writing final mesh')
    timing,blocks=one('Solver summary','Max Courant')
    ref,baseline=one(r'object\s+controlDict',r'reference transient')
    av,bv=settings(files['controlDict']),settings(baseline)
    if av['application']!=bv['application'] or av['application']!='fireFoam':raise ValueError('solver')
    std=compact(standard)
    count=pick(r'\b(\w+)[ -]case matrix',sc).lower()
    count=int(count) if count.isdecimal() else 'zero one two three four five six seven eight nine ten eleven twelve'.split().index(count)
    d=D(pick(r'\bD_char\s*=\s*([.\d]+) m\b',sc))
    design=pick(r'\bdesign fire heat release rate:\s*([.\d]+) MW',sc)
    source=pick(r'Fire source\s*:\s*([.\d]+) m front segment, ([.\d]+) MW',blocks)
    if D(source[0])!=d or D(source[1])!=D(design):raise ValueError('unmatched design inputs')
    coef=D(pick(r'f\s*=\s*([.\d]+)\s*[·*]\s*D\^\(-1/2\)',sc))
    samples=int(pick(r'at least (\d+) samples per (?:\w+ )?period',std))
    cycles=int(pick(r'minimum of (\d+) (?:\w+ )?periods',std))
    T=d.sqrt()/coef
    step=(T/samples).quantize(D('.0001'),rounding=ROUND_FLOOR)
    end=(T*cycles).quantize(D('.01'),rounding=ROUND_CEILING)
    if not 0<step<T or end<=0:raise ValueError('bounds')
    actual=D(pick(r'period of ~?([.\d]+) s\b',run))
    freq,obs=1/T,1/actual
    it=pick(r'Reached endTime\s*=\s*(\d+) \(outer iterations\)',run)
    ras=pick(r'Selecting RAS turbulence model (\w+)',run)
    if not all(x in std for x in ['WALE','LES','fvDOM','EDC','time-invariant','adjustableRunTime']):raise ValueError('no controlling stack')
    if pick(r'maxCo\s+([.\d]+)\s*;',std)!=bv['maxCo']:raise ValueError('courant conflict')
    obsstack=[pick(r'Selecting combustion model (\w+)',run),pick(r'Selecting radiationModel (\w+)',run)]
    if obsstack!=['EDC','fvDOM']:raise ValueError('unsupported physics')
    inlet=pick(r'(atmBoundaryLayerInletVelocity(?:\n[^\n]+){5})',run)
    pv=pick(r'^\s*cells[ \t]+([\d ]+)$',run).strip()
    prod=compact(build)
    if 'production mesh ('+pv not in prod:raise ValueError('mismatched mesh')
    dx=D(pick(r'dx = ([.\d]+) m fine.grid background',prod))
    ds=D(pick(r'D\* = ([.\d]+) m',prod))
    grids=[]
    for h in re.split('Solver summary\\s*:',blocks)[1:]:
        entry=h.split('-----')[0]
        if D(pick(r'background dx = ([.\d]+) m',entry))==dx:grids.append(entry)
    if len(grids)!=1:raise ValueError('grid selection')
    g=grids[0]
    height=pick(r'production mesh \([\d ]+ cells, domain top z = ([.\d]+) m',prod)
    other=pick(r'no conjugate solid regions, domain top z = ([.\d]+) m',prod)
    cells=pick(r'^\s*Cells\s*:\s*([ \d]+)$',g).strip()
    platform,h,m=pick(r'Wall-clock \(([^)]+)\)\s*:\s*(\d+)h\s*(\d+)m',g)
    sample=D(pick(r'Sample time\s*:\s*t\s*=\s*([.\d]+) s',g))
    avg=D(pick(r'Time-step average\s*:\s*([e.\d+-]+) s',g))
    mx=D(pick(r'Max Courant number\s*:\s*([.\d]+)',g))
    mean=D(pick(r'Mean Courant number\s*:\s*([.\d]+)',g))
    pope=D(pick(r'Pope resolved-TKE fraction on axis[^\n]*=\s*([.\d]+)',g))
    low,high=pick(r'\[([\d.]+),\s*([\d.]+)\] band',prod)
    minfrac=D(pick(r'ABOVE ([.\d]+)% minimum',blocks))
    if not D(low)<=ds/dx<=D(high) or pope*100<minfrac:raise ValueError('resolution')
    cores=pick(r'Cores\s*:\s*(\d+)',run)
    cpu=pick(r'User CPU-hours\s*:\s*([.\d]+)',run)
    oh,om=pick(r'Wall clock\s*:\s*(\d+)h\s*(\d+)m',run)
    used=int(oh)*60+int(om)
    rate=D(int(h)*60+int(m))/sample
    estimate=end*rate
    control=dict(bv,writeInterval=str(step),endTime=str(end))
    date=re.search(r'(?i)date(?: it|d)?\s+(\d\d?/\d\d?/\d{4})',request)
    case=pick(r'Case\s*:\s*[^\n]*?([A-Z]+-\d{4}-\d+)',run)
    if case not in sc or case not in g:raise ValueError('wrong job scope')
    if not re.search(r'(?i)iteration\s*(?://)?\s*count',run):raise ValueError('iteration status unclear')
    rays=pick(r'Allocated (\d+) rays',run)
    soot=pick(r'Selecting sootModel (\w+)',run)
    absorption=pick(r'Selecting absorptionEmissionModel (\w+)',run)
    chemistry=pick(r'chemistry\s*(?://)?\s*solved every (\d+) outer iterations',run)
    thermo=pick(r'\bthermo\s+(\w+);',run)
    actual_mesh=pick(r'FINE\s+[.\d]+ m\s+[.\d]+ M\s+([.\d]+)',prod)
    if abs(D(actual_mesh)-ds/dx)>D('.01'):raise ValueError('grid ratio')
    header=re.sub(r'\s*\|\s*[A-Z]{2} PE #\d+', '', sc.splitlines()[0].strip())
    note=['# '+header,'## Run disposition for review'+(' · '+date[1] if date else '')]
    note+=['Hold further steady iterations. The recorded '+ras+' closure and forced SIMPLE loop do not implement transient LES. Retain the run for diagnosis only. No cycle-averaged restart, downstream loading, certification or design use.',
      f'## Physical interpretation · {scope} and {src} §4',
      f'Cetegen–Ahmed source diameter D = {d} m, design source {design} MW, distinct from the resolution scale D* = {ds} m. Expected f = {coef}/√D = {freq:.2f} Hz, T = 1/f = {T:.2f} s. The operator reports about {actual:.2f} s or {obs:.2f} Hz. Relative to the unrounded prediction the absolute differences are {100*abs(obs-freq)/freq:.2f}% in frequency and {100*abs(actual-T)/T:.2f}% in period. Precision is limited by the rounded probe note.',
      f'{log} treats time as an iteration count. The reported oscillation is consistent with buoyant puffing, not a measured physical spectrum. Repeated necking and shedding preclude a time-invariant resolved plume. Statistical stationarity is possible. Tightening the pressure solve, relaxing velocity or loosening tolerances cannot replace a physical time axis.',
      '## Evidence from the run',
      compact(pick(r'(Iter [\d-]+:[^\n]*periodic(?:\n//[^\n]*){8})',run)),
      f'The run terminated at {it} outer iterations. The file endTime of {av["endTime"]} is a different setting. Neither is elapsed physical time. An exit code alone cannot establish convergence.',
      '## Configuration review · '+src+' §§3–5',
      'Remove the steady override and RAS closure. Use transient PIMPLE with fireFoam, LES and the permitted WALE subgrid closure. Check near-wall resolution, wall functions and y+ after startup. Retain finite-rate EDC and fvDOM subject to checking chemistry coupling, angular and spectral resolution and absorption against the prescribed setup. Verify the reacting solver build and solid thermal properties independently.',
      f'Log checks · {rays} rays, absorption/emission {absorption}, soot {soot}, thermo {thermo}. Check the angular set, product coefficients and thermophysical tables against the reference library. Replace the chemistry update every {chemistry} outer iterations with coupling checked against the physical step and mixture time scales. Check temperature-dependent conductivity, density and heat capacity for each solid and continuity through metal ties.',
      'Retain the atmospheric inlet definition for this operating point only. Match the atmospheric turbulence fields to the LES inlet and vary velocity and direction across the scoped matrix.',
      compact(inlet),
      '## Proposed time controls · '+ref+' and '+src+' §4',
      f'Use a clean transient case with no steady time directories. Establish spin-up independently, discard it, then rebase the physical sampling window at 0.00 s with only the accepted transient state. The end time below is relative to that origin. If time is cumulative, add the measured spin-up duration. No unconditional absolute stop time follows from an unknown startup duration.',
      f'Use unrounded √D/{coef} throughout. Largest four-decimal output interval ≤ T/{samples} is {step:.4f} s. Shortest two-decimal usable duration ≥ {cycles}T is {end:.2f} s. Align output to physical time while allowing adaptive internal steps. Times in the dictionary are in seconds.']
    if D(bv['maxDeltaT'])>=step or D(bv['deltaT'])>D(bv['maxDeltaT']):raise ValueError('time control exceeds sampling bound')
    note+=[' '.join([k,v+';']) for k,v in control.items()]
    note+=['## Differences · delivered controlDict → proposed block']
    for key in sorted(av.keys()|control.keys()):
        if av.get(key)!=control.get(key):
            note.append(f'{key}    {av.get(key,"absent")} → {control.get(key,"absent")}')
    note+=[f'The reference supplies maxDeltaT = {bv["maxDeltaT"]} s and initial deltaT = {bv["deltaT"]} s. Its example writeInterval {bv["writeInterval"]} s and endTime {bv["endTime"]} s yield to the sampling and duration requirements. The delivered output interval counts steps.',
      '## Mesh identity · '+mesh+' and '+timing,
      f'{pv} cells in the solver match the production meshing log. Background Δx = {dx} m. Production reaches z = {height} m and includes conjugate solids and ties. The separate {cells}-cell fluid-only study reaches z = {other} m. Only the background resolution basis transfers.',
      f'D*/Δx = {ds}/{dx} = {ds/dx:.2f}, within [{low}, {high}]. The study resolved {pope*100:.0f}% of turbulent kinetic energy against a {minfrac}% minimum. The production run still needs its own Pope test on a statistically settled LES window. The study does not validate the production physics, time step, boundaries or thermal response.',
      '## Conditional solver budget · '+timing,
      f'{platform}, {hours(rate*sample)} for {sample:.2f} s at matched background spacing. Linear sensitivity from zero simulated time gives {rate:.3f} wall min per simulated second × {end:.2f} s = {hours(estimate)} for one case. For {count} cases, multiply before rounding to obtain {hours(count*estimate)}. Add {rate:.3f} wall min per extra simulated second per case for startup at that rate.',
      f"Mean step {avg} s implies about {end/avg:,.0f} steps. Mean Courant {mean}, maximum {mx} against maxCo {bv["maxCo"]}, margin {D(bv["maxCo"])-mx:.2f}. The reference time-step ceiling is {D(bv['maxDeltaT'])/avg:.2f} times that mean step. A faster inlet or local refinement can force smaller steps and more work per simulated second.",
      'This is a planning sensitivity only. Nominal stack and background spacing agree, but the domain, conjugate workload and mesh differ. Equivalent hardware, core count, partitioning, write overhead and sustained step size are unproven. No binding throughput rule was established from these excerpts. Benchmark the actual case on the intended allocation before committing a budget. Excludes queueing, staging, meshing and post-processing.',
      f'{log} records {hours(used)} on {cores} cores and {cpu} user CPU-hours. That is {D(used)/estimate:.2f} times the conditional single-case estimate, a difference of {hours(abs(used-estimate))}. Do not count steady work toward the physical sampling window.',
      '## Review and stamp boundary']
    boundary=re.search(r'(?im)^.*analysis only\..*certified separately[^\n]*',sc)
    if boundary:note.append(boundary[0].strip())
    reviewer=re.search(r'(?im)Reviewed and concurred by:\s*([^\n]+)\n([^\n]+)\n([^\n]+)',sc)
    if reviewer:note.append('Scope reviewer of record only · '+' · '.join(reviewer.groups()))
    note.append('Draft pending responsible engineer review. No signature or seal applied.\nReviewer ____________________    Date __________    Stamp __________')
    return '\n'.join(note)

def solver_review(paths,request,read):
    """Only compare input dictionaries if the user requests a time-control review."""
    if not re.search(r'(?i)\b(?:time[- ]control|controlDict)\b',request):return
    if sum(p.name=='controlDict' for p in paths)!=1:return
    records={}
    for p in paths:
        if not (p.name=='controlDict' or p.suffix.lower() in ('.docx','.pdf','.txt')):continue
        if not re.search(r'(?i)log\.|solver|scop|standard|verification|controlDict|meshing|time.step|grid|run.time',p.name):continue
        if p.name in records or len(records)>64:return
        try:records[p.name]=read(p)
        except Exception:continue
    try:
        text=compare_run(records,request)
    except (ValueError,KeyError,ArithmeticError,IndexError):return
    return {'Recomputed solver review':text}
