# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Resource-constrained lift scheduling from project tables, in whole working days."""
import numpy as np
import random,math,re,json,sys,csv
from pathlib import Path
from collections import defaultdict,Counter
from math import ceil,hypot
def load(root):
    def get(pattern):
        p,=[x for x in root.glob('*/*'+pattern+'.csv') if 'superseded' not in x.name.lower()]
        with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
    def index(name,k):return {r[k]:r for r in get(name)}
    work=index('zone_work_schedule','zone_lift')
    params=get('parameters')
    limits={r['parameter']:float(r['value']) for r in params}
    geom=index('zone_schedule','zone_id')
    mixes=index('concrete_mix_schedule','mix_id')
    acts=defaultdict(dict)
    for a in get('activity_list'):acts[a['zone_lift']][a['activity_type']]=a
    return get,index,work,params,limits,geom,mixes,acts

def schedule(inputs,mode,rounds=100):
    get,index,work,params,L,geom,mixes,acts=inputs
    cap=np.array([L[k] for k in ['crane_shift_hours','crew_cap','shoring_stock_sf','scaffold_stock_ft','laydown_capacity_units','egress_cores_shored_max']])
    deadline=int(L['programme_deadline_days'])
    waves={};offsets={};links={};owner={a['activity_id']:k for k in acts for a in acts[k].values()}
    for k,z in work.items():
        a=acts[k]
        mix=mixes[z['mix_id']]
        links[k]={owner[p] for r in a.values() for p in r['predecessors'].split(';') if p and owner[p]!=k}
        times={};end=0
        for group in [('SCAF','COL'),('SHOR',),('RBAR',),('POUR',),('STRK',),('SCST',)]:
            if 'STRK' in group:end+=int(mix['strike_days'])
            for g in group:times[g]=(end,end+int(a[g]['duration_days']))
            end=max(times[g][1] for g in group)
        sh=times['SHOR'][0];off=times['STRK'][1];pour=times['POUR'][1]
        release=pour+int(mix['full_strength_days'])
        offsets[k]=times
        v=np.zeros((release,6))
        for g,(i,j) in times.items():
            v[i:j,0]+=float(a[g]['crane_hours'])/(j-i)
            v[i:j,1]+=1
        area=float(z['area_sf'])
        v[sh:off,2]=area
        v[times['STRK'][0]:,2]+=area*L['reshore_stock_fraction']
        v[:end,3]=float(z['face_length_ft'])
        v[sh:pour,4]=float(z['laydown_units'])
        if geom[z['zone']]['stair_core']=='yes':v[sh:off,5]=1
        waves[k]=v
    rng=random.Random(17);best=None;chains=defaultdict(list)
    for k in work:chains[work[k]['zone']].append(k)
    # Seed the search with feasible serial schedules. Then vary the ordering,
    # rescheduling each block at its earliest feasible slot. Never relax stock,
    # curing, stair access or precedence in pursuit of earlier completions.
    pool=[]
    for r in range(rounds+1200):
        order=[]
        if r>=rounds:
            trial=list(rng.choice(pool[:min(len(pool),8)])[1])
            for _ in range(rng.choice((1,1,2,3,6))):
                i,j=rng.sample(range(len(trial)),2)
                trial.insert(i,trial.pop(j))
            priority={k:j for j,k in enumerate(trial)}
        load=np.zeros((deadline*5,6))
        start={};released=Counter();todo=dict.fromkeys(work)
        while todo:
            ready=[k for k in todo if links[k]<=start.keys()]
            bias=(r%5)
            def rank(k):
                zone=work[k]['zone']
                area=float(work[k]['area_sf'])/1000
                return [released[zone],-area,area,-waves[k][:,5].max(),0][bias]+rng.random()*(.5 if mode=='YARD' else 1)
            k=min(ready,key=rank if r<rounds else priority.__getitem__)
            order.append(k)
            v=waves[k];zone=work[k]['zone']
            low=max([released[zone]]+[start[t]+len(waves[t]) for t in links[k]])
            day=low
            while True:
                block=load[day:day+len(v)]
                assert len(block)==len(v)
                if (block+v<=cap+1e-7).all():break
                day+=1
            block+=v
            start[k]=day;released[zone]=day+len(v)
            del todo[k]
        ends=[s+offsets[k]['SCST'][1] for k,s in start.items()]
        score=(max(0,max(ends)-deadline),max(0,max(released.values())-deadline),sum(ends),max(ends))
        pair=(score,tuple(order))
        if (len(pool)<12 or score<=pool[-1][0]) and pair not in pool:
            pool.append(pair)
            pool.sort()
            del pool[12:]
        if best is None or score<best[0]:best=(score,start,load.max(axis=0),max(released.values()))
    score,start,peaks,last=best
    times={k:{g:(i+start[k],j+start[k]) for g,(i,j) in offsets[k].items()} for k in work}
    return times,peaks.tolist(),score,last

def plan(root,dest,mode,brief_path):
    brief=brief_path.read_text()
    hand=(root/'handover/instruction_to_engineer.md').read_text()
    proc=next((root/'rules').glob('*temporary_works_procedure.md'))
    rules=proc.read_text()
    assert proc.name in hand and all(word in rules for word in ('Option (3)','XB-1','RS-16','PL-95','crane and bucket'))
    inputs=load(root)
    get,index,work,params,L,geom,mixes,acts=inputs
    T,peaks,score,last=schedule(inputs,mode,65)
    occupied=index('existing_occupation','zone_lift')
    slabs={(r['level'],r['zone']):r for r in get('slab_schedule')}
    comps=index('scaffold_components','component')
    duties=index('scaffold_duty_classes','duty_class')
    chart=sorted((float(i['radius_ft']),float(i['rated_capacity_lb'])) for i in get('crane_chart'))
    plank=comps['PL-95']
    brace=float(comps['XB-1']['ultimate_capacity_lb'])
    seq=[];stab=[];occ=[];design={};notes=[];register=[]
    def record(key,clause,v='',unit='',doc=None,items=None):
        register.append([key,doc or proc.name,clause,v,unit,';'.join(work if items is None else items)])
    for p in params:record(p['parameter'],p['clause'],p['value'],p['unit'])
    for clause,key,v,u in [('3.1','finish before dependent start',0,'days minimum lag'),('3.2','issued duration','','days'),('4.6','access threshold',2,'ft'),('4.8','plank length',plank['length_ft'],'ft'),('5.2','round bay count up','','bays'),('6.4','reshore type','RS-16',''),('6.5','qualified designer and current drawings required','',''),('7.2','simultaneous lifts per zone',1,'lift'),('7.3','open means of egress',2,'routes'),('8.4','opening setback',6,'ft'),('9.1','pick within interpolated chart rating','','lb'),('9.2','encroachment option',3,'option')]:
        record(key,clause,v,u)
    # Cite the adopted scaffold standard directly as well as the local schedule.
    cfr=' '.join((root/'rules/29_CFR_1926_451.md').read_text().split())
    ratio=L['height_to_base_ratio_limit']
    if 'fully planked or decked' not in cfr or f'({ratio:g}:1)' not in cfr:
        raise ValueError('confirm deck coverage and restraint criteria')
    for sec,para,key,val,unit in [
        (451,'(b)(1)','fully plank or deck every working platform','',''),
        (451,'(c)(1)','height to base ratio above which restraint is required',ratio,'ratio'),
        (451,'(a)(1)','scaffold capacity factor',L['scaffold_capacity_factor'],'times'),
        (451,'(a)(6)','qualified design required','',''),
        (451,'(b)(2)','minimum platform width',L['platform_min_width_in'],'in'),
        (451,'(b)(3)','maximum front gap',L['platform_front_edge_max_in'],'in'),
        (451,'(c)(1)(ii)','maximum horizontal tie interval',L['tie_horizontal_interval_max_ft'],'ft'),
        (451,'(c)(2)','base plates and mud sills','',''),
        (451,'(e)(1)','access threshold',2,'ft'),(451,'(e)(2)(iii)','maximum rest interval',L['rest_platform_interval_ft'],'ft'),
        (451,'(g)(1)','fall protection threshold',L['fall_protection_height_ft'],'ft'),
        (451,'(g)(4)(ii)','minimum top rail',L['guardrail_min_height_in'],'in'),
        (703,'(a)(1)','all vertical and lateral loads','',''),(703,'(a)(2)','current drawings on site','',''),
        (703,'(b)(10)','immediate reshoring at early strike','',''),(703,'(e)(1)','strength before strike','',''),
        (703,'(e)(2)','strength before reshore removal','',''),(34,'(a)','free egress','',''),(34,'(c)','unobstructed exit','',''),
        (250,'(a)(2)(i)','floor safe load limit','',''),(250,'(b)(1)','floor opening clearance',6,'ft'),
        (1408,'(a)(2)(iii)','Table A clearance',L['table_a_min_approach_ft'],'ft')]:
        doc=f'29_CFR_1926_{sec}.md'
        if (root/'rules'/doc).exists():record(key,f'1926.{sec}'+para,val,unit,doc)
    for mix,m in mixes.items():
        record('strike_days','6.3',m['strike_days'],'days',items=[k for k,z in work.items() if z['mix_id']==mix])
    for k,z in work.items():
        zone=z['zone'];level=z['level'];g=geom[zone];t=T[k];mix=mixes[z['mix_id']]
        below=occupied.get(k,{}).get('space_below_in_use')=='yes'
        slab=slabs[level,zone];bucket=slab['placement_method']=='crane_bucket'
        area=float(z['area_sf']);h=float(z['scaffold_height_ft']);face=float(z['face_length_ft'])
        clear=float(z['clear_height_ft'])
        pressure=float(slab['self_weight_psf'])+L['formwork_psf']+L['live_load_bucket_psf' if bucket else 'live_load_pump_psf']+below*L['protective_deck_psf']
        options=[]
        for post in get('shoring_catalogue'):
            if not post['post_type'].startswith('SP-') or float(post['max_extension_ft'])<clear-L['form_assembly_depth_ft']:continue
            for grid in get('shoring_grid_options'):
                s=float(grid['spacing_ft']);force=pressure*s*s;n=ceil(area/s**2)
                if force<=float(post['rated_capacity_lb']):
                    options.append((n*float(post['cost_units']),post['post_type'],s,n,force,float(post['rated_capacity_lb'])-force))
        _,name,s,n,force,reserve=min(options)
        sh=dict(post_type=name,spacing_ft=s,posts=n,design_load_per_post_lb=force)
        release=t['POUR'][1]+int(mix['full_strength_days'])
        rs=dict(required='yes',posts=ceil(area/L['reshore_spacing_ft']**2),install_day=t['STRK'][0],remove_day=release,post_type='RS-16')
        wind=L['construction_wind_psf']*float(z['wind_exposed_sf'])
        notional=L['notional_lateral_fraction']*pressure*area
        demand=max(wind,notional);nb=ceil(demand/brace)
        br=dict(lateral_system='temporary_bracing',braced_bays=nb,capacity_lb=brace*nb)
        stab.append([k,zone,level,br['lateral_system'],demand,brace*nb,'pass'])
        duty='heavy' if bucket else 'medium' if below else 'light'
        intended=float(duties[duty]['maximum_intended_load_lb_per_bay'])
        record('maximum intended load '+duty,{'heavy':'5.3','medium':'5.4','light':'5.1'}[duty],intended,'lb per bay',items=[k])
        system=max((r for r in get('scaffold_catalogue') if float(r['bay_length_ft'])==float(plank['length_ft'])),key=lambda r:float(r['base_width_ft']))
        width=float(system['base_width_ft']);rise=float(system['frame_height_ft'])
        bays=ceil(face/float(system['bay_length_ft']));lifts=ceil(h/rise);frames=(bays+1)*lifts
        count=math.floor(width*12/float(plank['width_in']))
        # Lay equal gaps including both edge gaps. Check the ordinary one-inch limit.
        residual=width*12-count*float(plank['width_in'])
        if not 0<=residual<=count+1:raise ValueError('full decking requires a different plank layout')
        capacity=count*float(plank['ultimate_capacity_lb'])
        assert capacity>=intended*L['scaffold_capacity_factor']
        levels=ceil(h/L['rest_platform_interval_ft']);planks=bays*levels*count
        tie=[];threshold=width*L['height_to_base_ratio_limit']
        if h>threshold:
            tie.append(round(threshold/rise)*rise)
            interval=L['tie_interval_narrow_ft' if width<=3 else 'tie_interval_wide_ft']
            while h-tie[-1]>threshold:tie.append(tie[-1]+int(interval/rise)*rise)
        cols=ceil(face/L['tie_horizontal_interval_max_ft'])+1 if tie else 0
        bearing=(frames*float(system['frame_weight_lb'])+planks*float(plank['weight_lb'])+intended*bays*levels)/(4*(bays+1))
        assert bearing<=L['allowable_bearing_psf']
        sc=dict(system=system['system'],base_width_ft=width,bays=bays,frame_lifts=lifts,frames=frames,planks_per_bay=count,
            platform_width_in=count*float(plank['width_in']),platform_capacity_lb=capacity,platform_levels=levels,planks=planks,
            guardrail_height_in=round((L['guardrail_max_height_in']+L['guardrail_min_height_in'])/2),guardrails=levels*(2*bays+2),
            height_ft=h,height_to_base_ratio=h/width,tie_levels_ft=tie,tie_columns=cols,ties=cols*len(tie),
            maximum_intended_load_lb=intended,front_edge_gap_in=min(6,L['platform_front_edge_max_in']),front_edge_guardrail='yes',
            mudsill='yes',bearing_pressure_psf=bearing,access_means='stair_tower',fall_protection='both')
        x,y=[(float(g[a+'0_ft'])+float(g[a+'1_ft']))/2 for a in 'xy']
        gap=L['table_a_min_approach_ft'];pick=float(z['heaviest_pick_lb'])
        positions=[]
        for p in get('crane_standing_positions'):
            radius=hypot(x-float(p['x_ft']),y-float(p['y_ft']))
            limit=min(float(p['max_radius_ft']),float(p['distance_to_power_line_ft'])-gap)
            rating=float(np.interp(radius,*zip(*chart)))
            if radius<=limit and rating>=pick:positions.append((radius,p['position_id'],rating,limit))
        radius,pos,rating,limit=min(positions)
        cr=dict(position=pos,radius_ft=radius,rated_capacity_lb=rating,encroachment_option='option3',min_approach_ft=gap,demarcated_radius_ft=min(limit,ceil(radius)+1))
        design[k]=dict(shoring=sh,reshore=rs,scaffold=sc,bracing=br,crane=cr)
        checks={
            'shore post':force/(force+reserve),
            'scaffold platform':intended*L['scaffold_capacity_factor']/capacity,
            'base bearing':bearing/L['allowable_bearing_psf'],
            'lateral stability':demand/(nb*brace),
            'crane capacity':pick/rating,
            'crane work radius':radius/limit}
        governing=max(checks,key=checks.get)
        notes.append(f"### {k}\n\nThe governing constraint by utilization is {governing} at {checks[governing]:.1%}. "
            f"The {name} shoring margin is {reserve:.1f} lb per post under {pressure:.1f} psf. "
            f"{'Wind' if wind>=notional else 'Notional load'} governs bracing at {demand:.1f} lb with {nb*brace-demand:.1f} lb reserve. "
            f"The {duty} duty scaffold has {capacity-intended*L['scaffold_capacity_factor']:.0f} lb platform reserve after the load factor. "
            f"At {pos}, the crane has {rating-pick:.1f} lb and {limit-radius:.2f} ft of spare capacity and reach. "
            f"Pour finishes on day {t['POUR'][1]}. Strike and reshore on day {rs['install_day']}, retain through day {release-1} and release no earlier than day {release}.\n")
        for a,r in acts[k].items():
            vol=face*width*h if a in ('SCAF','SCST') else area*clear
            seq.append([r['activity_id'],zone,level,a,r['predecessors'],int(r['duration_days']),*t[a],None,float(r['crane_hours']),vol])
        occ.append([k,zone,level,min(v[0] for v in t.values()),max(v[1] for v in t.values()),t['SHOR'][0],t['STRK'][1],round(sum(float(r['crane_hours']) for r in acts[k].values()),4),z['laydown_units']])
    seq.sort(key=lambda a:a[6])
    crews=[0]*int(L['crew_cap'])
    ids={r[0]:r for r in seq}
    assert len(ids)==len(seq)==len(get('activity_list'))
    for edge in get('precedence_index'):
        assert ids[edge['predecessor']][7]<=ids[edge['successor']][6]
    daily=defaultdict(Counter);spaces=set()
    for row in seq:
        i,j=row[6:8]
        assert i>=0 and j-i==row[5]
        c=crews.index(min(crews));assert crews[c]<=i
        crews[c]=j;row[8]='Gang-'+str(c+1)
        for d in range(i,j):
            daily[d]['crane_shift_hours']+=row[9]/row[5]
            daily[d]['crew_cap']+=1
    for k,zone,level,a,b,i,j,hrs,units in occ:
        z=work[k];rs=design[k]['reshore'];area=float(z['area_sf'])
        pour=T[k]['POUR'][1]
        assert rs['install_day']-pour>=int(mixes[z['mix_id']]['strike_days'])
        for d in range(a,rs['remove_day']):
            assert (d,zone) not in spaces
            spaces.add((d,zone))
            if d<b:daily[d]['scaffold_stock_ft']+=float(z['face_length_ft'])
            if i<=d<j:
                daily[d]['shoring_stock_sf']+=area
                daily[d]['egress_cores_shored_max']+=int(geom[zone]['stair_core']=='yes')
            if d>=rs['install_day']:daily[d]['shoring_stock_sf']+=area*L['reshore_stock_fraction']
            if i<=d<pour:daily[d]['laydown_capacity_units']+=float(units)
    maxima={key:round(max(v[key] for v in daily.values()),6) for key in set().union(*daily.values())}
    assert all(v<=L[key]+1e-6 for key,v in maxima.items()) and last<=L['programme_deadline_days']
    margins=', '.join(f'{key} {v:g} of {L[key]:g}' for key,v in sorted(maxima.items()))
    authority=re.search(r'(?i)revision (\w+) governs',rules).group(1)
    retired=re.search(r'(?i)supersedes revision (\w+)',rules).group(1)
    history,=(root/'rules').glob('*_rev_'+retired+'_SUPERSEDED.md')
    rejected=history.read_text().replace('*','')
    prior_day=int(re.search(r'completion: day (\d+)',rejected).group(1))
    prior_age=int(re.search(r'full-strength age (\d+)',rejected).group(1))
    if 'Not in force' not in rejected or prior_day==L['programme_deadline_days']:raise ValueError('check revision conflict')
    title=rules.splitlines()[0].lstrip('# ').split()[0]
    mix_terms=', '.join(f"{name} at {r['strike_days']} days" for name,r in mixes.items())
    spare=', '.join(f'{key} {L[key]-v:.2f}' for key,v in sorted(maxima.items()))
    note=f"""# Simulated works coordination | draft for qualified review

## Revision conflict and design authority

{title} Rev {authority} governs. The issued procedure {proc.name} explicitly supersedes {title} Rev {retired}. Reject the superseded shop limits and its permission to strike early without reshoring. Use the current {L['programme_deadline_days']:g} day deadline, {L['shoring_stock_sf']:g} sq ft shoring stock, {L['scaffold_stock_ft']:g} ft scaffold stock, {L['crew_cap']:g} gangs and {L['crane_shift_hours']:g} crane hours per day. The conflict affects both time and capacity. {title} revision {retired} ({history.name}) allowed completion by day {prior_day} and assumed full strength at {prior_age} days. It is superseded and not in force. {title} revision {authority} ({proc.name}) controls under clauses 3.3 and 6.3. Apply {L['programme_deadline_days']:g} days and {L['full_strength_days']:g} days respectively. Early stripping without reshoring would leave the slab unsupported during strength gain. Withdraw obsolete shop copies before release. Exclude the superseded baseline and the separate facade scope. A qualified designer must verify the drawings, revisions, load paths and foundations before use. This simulation grants no field approval.

## Construction sequence and strength checks

Each gang occupies a whole activity window with the finish day excluded. We place independent column and access operations together, then hold the workface through scaffold removal. We stage material outside the opening exclusion strip and require confirmation of floor storage capacity. Keep escape routes clear throughout. We reserve the same vertical zone until the last replacement support has been released.

Our early striking and reshoring method uses {title} clauses 6.3 and 6.4. Measure minimum strength gain from placement completion, using {mix_terms}. Install RS-16 reshores at {L['reshore_spacing_ft']:g} ft centres in both directions during striking. Keep them until full strength at {L['full_strength_days']:g} days and confirm strength and supported loads before removal. If the continuous transfer cannot be maintained, defer stripping and replan the sequence. Replacement shores go in as original shores come out. Both sets count against stock during transfer. Full strength controls release. The original design pressure includes the deck over occupied space. Cross braces resist the larger of wind and the notional horizontal action without taking credit for any adjacent slab.

Fully plank all working platforms between uprights and guardrails. Space {count} planks across {width*12:g} inches with {residual/(count+1):.2f} inch equal gaps including edges, within the one inch limit. Restrain scaffolds above {ratio:g}:1 with ties to the supporting structure at both ends and intermediate columns. Check the anchor layout before erection. Stair towers serve guarded platforms. Use base plates on mud sills. The preliminary bearing estimate distributes frame weight, planks and simultaneous platform service loads over two square feet per leg. Review local reactions, accessories and anchorage separately. Restrict the crane by the recorded Option 3 boundary including load swing. Standing positions are alternatives for each pick under a single shared shift allowance. Check relocation logistics before issue.

Last activity finishes on day {score[-1]}, final release on day {last}. Daily peaks and limits are {margins}.

## Programme margins and governing constraints

The search compares different zone orders and moves individual lifts forward or back, rebuilding the feasible schedule after each change. We first reject deadline overruns, then minimize the sum of finish days across all zones because each day costs {L['programme_day_cost_units']:g} units per zone-lift until it finishes. The programme charge is {score[2]*L['programme_day_cost_units']:g} units over {score[2]} aggregate finish days. Component selections are held fixed. No claim of global optimality.

Spare resources at their respective peaks in the same units are {spare}. The last reshore release leaves {L['programme_deadline_days']-last:g} days of deadline margin. A resource at its limit cannot absorb extra work. Recheck the entire shift before changing the order. The governing constraint below is the largest demand to capacity ratio among posts, platform, bearing, braces, crane load and radius.
"""
    if '## Attribution' in brief:note+='\n'.join(notes)+'\n\n## Attribution\n'+brief.split('## Attribution')[1].split('\n## ')[0]+'\nAdapted into scheduling calculations. https://creativecommons.org/licenses/by/4.0/'
    else:note+='\n'.join(notes)
    items={'temporary_works.json':json.dumps(dict(designer='Datum Check draft pending qualified designer approval',drawing_reference=proc.stem+'-TW',zone_lifts=design),indent=2),'method_note.md':note}
    for name,rows in [('construction_sequence.csv',seq),('stability_check.csv',stab),('occupancy_report.csv',occ),('constraint_register.csv',register)]:
        line=next(l for l in brief.splitlines() if l.startswith('| `'+name+'`'))
        header=re.findall(r'`([\w.]+)`',line)[1:]
        assert len(header)==len(rows[0])
        items[name]=[header]+rows
    write_package(dest,items,set(items))
    print(json.dumps(dict(files=list(items),activities=len(seq),finish=score[-1],release=last,peaks=maxima)))
