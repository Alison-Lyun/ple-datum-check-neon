# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Minimize issue costs over permissible comment dispositions and whole-discipline bundles."""
def pack(index,issued,cap):
    groups=defaultdict(list)
    for sn in sorted(issued):groups[index[sn]['DISCIPLINE_DESIGNATOR']].append(sn)
    def size(group):return sum(float(index[s]['PLOT_PDF_MB']) for s in group)
    blocks=sorted(groups.values(),key=size,reverse=True)
    size_cap,page_cap=cap
    if any(size(g)>size_cap+1e-6 or len(g)>page_cap for g in blocks):raise ValueError("Discipline exceeds a bundle limit")
    best=blocks
    def visit(i,bins):
        nonlocal best
        if len(bins)>=len(best):return
        if i==len(blocks):
            best=bins
            return
        g=blocks[i]
        for j,b in enumerate(bins):
            if size(b+g)<=size_cap+1e-6 and len(b+g)<=page_cap:visit(i+1,bins[:j]+[b+g]+bins[j+1:])
        visit(i+1,bins+[g])
    visit(0,[])
    return best

def optimize(index,rows,terms,memo,rates,mode,cap,layers,fees,windows):
    start=dt.date.fromisoformat(str(rates['Production start'])[:10])
    bp=terms['PACKAGE']
    advertised=bool(terms['ADVERTISED_DATE'])
    day=re.search(re.escape(bp)+r' is scheduled to advertise on (\d+ \w+ \d{4})',memo)
    ad=dt.datetime.strptime(day[1],'%d %B %Y').date() if day else dt.date.fromisoformat(terms['ADVERTISED_DATE'] or terms['ADVERTISEMENT_SCHEDULED'])
    bid=dt.date.fromisoformat(terms['BID_OPENING'])
    latest=max([int(s['CURRENT_REVISION']) for s in index.values() if s['CURRENT_REVISION'].isdigit()]+[0])
    for s in index.values():
        if s.get('added'):s['PLOT_PDF_MB']=rates['Added sheet plot size']
    opts=[r['id'] for r in rows if r['optional']]
    choices=[]
    for n in range(min(2**len(opts),4096)):
        reject={o for j,o in enumerate(opts) if n>>j&1}
        accepted=[r for r in rows if not r['reason'] and r['id'] not in reject]
        issued=set().union(*(r['changed']|r['impacted'] for r in accepted))
        if issued: issued.update(s for s,d in index.items() if d['SHEET_NAME'].strip().upper()=='DRAWING INDEX')
        added=sum(bool(index[x].get('added')) for x in issued)
        bundles=pack(index,issued,cap)
        days=math.ceil(len(issued)/rates['Production throughput'])+len(bundles)*rates['Bundle processing']+len(reject)*rates['Non-concurrence processing']
        for amend in ([True] if advertised else [False,True]):
            window=windows[1 if amend else 0]
            finish=start+dt.timedelta(days=days+window)
            if amend:finish=max(ad,finish)
            delay=max(0,(finish-(bid if amend else ad)).days)
            full=[s for s in issued if amend and index[s]['history']>=8]
            costs=[len(full)*rates['Revision block overflow - replace oldest'],sum(len(index[s]['views'])>=3 for s in full)*rates['Revision block overflow - spill']]
            ledger=dict(bundles_usd=len(bundles)*rates['Re-issue bundle setup'],
                sheets_usd=round((len(issued)-added)*rates['Sheet re-issue']+sum(r['area'] for r in accepted)*rates['Markup incorporation'],2),
                added_sheets_usd=added*rates['Added sheet'],revision_marks_usd=amend*len(issued)*rates['Revision delta and cloud'],
                overflow_option_usd=min(costs),non_concurrence_usd=len(reject)*rates['Non-concurrence documentation'],
                delay_usd=fees[0]*delay+fees[1]*delay**2)
            ledger['total_usd']=round(sum(ledger.values()),2)
            basis=dict(issue_state='AMENDMENT' if amend else 'PRE_ADVERTISEMENT_REISSUE',change_number=f'{latest+1:04}' if amend else '',
                overflow_option=1+costs.index(min(costs)) if full else 'NONE',revision_layers=layers if amend else [],
                n_bundles=len(bundles),production_days=days,delay_days=delay,backcheck_window_days=window,ledger=ledger,
                title_block_defects=[dict(sheet=s,defect=k) for s in sorted(issued) for k in index[s]['defects']])
            key=(ledger['total_usd'],finish)
            choices.append((key if mode=='COST' else key[::-1],basis,reject,bundles,finish,costs))
    _,basis,reject,bundles,finish,costs=min(choices,key=lambda x:x[0])
    note=f"{bp} advertises {ad} with bid opening {bid}. "
    if day and str(ad)!=terms.get('ADVERTISEMENT_SCHEDULED'):
        note+=f"The later contracting officer memorandum overrides the earlier schedule date {terms.get('ADVERTISEMENT_SCHEDULED')}. "
    if basis['issue_state']=='AMENDMENT':
        note+=f"Advertised corrections require an amendment. Budget {windows[1]} calendar days under ER 415-1-11 section 6.e(4) for backcheck. Section 6.g requires resolution before opening. The {windows[0]} day pre-advertisement lead applies to another milestone. "
    else:
        note+=f"Resolve these changes in the original set before release. Use the {windows[0]} calendar day lead before advertisement in ER 415-1-11 section 6.g. The typical {windows[1]} day backcheck estimate in section 6.e(4) would not provide that lead. "
    for option in sorted(set(c[1]['issue_state'] for c in choices)):
        _,alt,_,_,end,_=min((c for c in choices if c[1]['issue_state']==option),key=lambda c:c[0])
        note+=f"{option} finishes {end}, delay {alt['delay_days']} days, USD {alt['ledger']['total_usd']:,.2f}. "
    note+=f"Selected {basis['issue_state']} by {mode.lower()} priority. "
    if basis['overflow_option']!='NONE':
        note+=f"Eight rows fit. Use option {basis['overflow_option']} consistently across the entire drawing set. Replacing oldest costs USD {costs[0]} versus USD {costs[1]} for spill after charging for crowded layouts. Choose the lower cost."
    return basis,reject,bundles,finish,note
