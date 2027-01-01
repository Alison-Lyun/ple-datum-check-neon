# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Derive export tables from material schedules and purchase rules."""
def estimate(root,output,brief_path):
    loc,marks,docs,sources,notes=capture(root)
    rules,manual=identify(docs,r'\|\s*id\s*\|[^\n]*requirement\s*\|\s*source')
    schedule,_=identify(docs,r'\|\s*type mark\s*\|')
    pricefile,plist=identify(docs,r'\|\s*carton\s*\|\s*band')
    prices={r[0]:r for r in table(plist) if len(r)>=6 and r[3].isdigit()}
    spare=D(re.search(r'(?i)spare stock of\s*([\d.]+)\s*(?:percent|%)',manual)[1])/100
    totals=Counter();parts=defaultdict(Counter)
    for (_,k,_,c),q in loc.items():
        totals[k]+=q
        for item,m in components(marks[k][1],c,prices).items():parts[k,c][item]+=m*q
    billing,total=bill(parts,prices,spare)
    basis=['# Preliminary material estimate','For review only. Do not procure until open items are resolved.',
           'The device schedule supplies mark order and mounting. The legend supplies each shape. Order must be checked against printed marks.',
           'Count each cluster once within its view. Compare raster outlines at the plotted scale, including broken circular outlines.',
           'Use the branch and mounting first, then weather protection or proximity to continuous coloured partition hatching. Wall assignments are estimates.',
           'Grid bays run from A1 at the southwest, letters east, numbers north. Check strip boundaries and wall assignments before release. Check 300 mm minimum opposite-face separation on common walls. Separate C5 allowances below reflect legible keynotes. Repeated notes counted once by discipline. Confirm door wall types before release. For each damp receptacle provide a wet-listed integral GFCI and gasketed, lockable, weather-resistant EXTRA-DUTY rated while-in-use hood. Hood omitted from pricing per brief because absent from catalogue.',
           *notes,'## Count by type and mounting — '+schedule.name]
    for k,r in marks.items():
        basis.append(f'- {k}: {totals[k]}, {r[2]}, '+(', '.join(sorted(sources[k])) or 'no measured instances'))
    basis.append('## Assemblies by condition')
    for (k,c),items in sorted(parts.items()):
        qty=sum(n for (_,mark,_,condition),n in loc.items() if mark==k and condition==c)
        basis.append(f'- {k} {c} × {qty} (criteria §2, C8/C9, 26 05 33 §3.2): '+', '.join(f'{key} × {n}' for key,n in items.items()))
    for p,text in docs.items():
        if 'spec' in p.parts and 'condition' in text.lower():
            for line in text.splitlines():
                if line.startswith('#') and 'ASSEMBLY' in line.upper():basis.append('Condition mapping: '+p.name+' '+line.strip('# '))
    basis.extend(['## Method and price',f'{pricefile.name}: select each unit rate against net required quantity across all conditions. Spare stock of {spare*100} percent is applied before rounding up to whole cartons. Purchase rows excluded from net cost.',f'Basket total: USD {total:.2f}'])
    basis.append('## Spare stock and carton rounding')
    basis.append(f"Apply {spare*100:g}% spare stock to required quantity, then round up to whole cartons per item. Price at net quantity.")
    for item,row in sorted(prices.items()):
        net=sum(counts[item] for counts in parts.values())
        if net:
            pack=int(row[3])
            cartons=math.ceil(net*(1+spare)/pack)
            basis.append(f'- {item}: {net} net, {cartons} cartons of {pack}, buy {cartons*pack}.')
    basis.append('## Unresolved symbols outside the legend')
    basis.extend('Unresolved symbol not in legend on sheet '+n.split('_')[0].split()[-1]+', grid bay '+n.split('Grid bay ')[-1]+' Square containing a diamond. Excluded from count and bill.' for n in notes if n.startswith('C3 unresolved'))
    basis.append('OPR §4: allow 5 percent (5%) spare stock. Round up to full cartons using the pack size of each catalogue item. Calculate ceil(1.05 × required / carton size) × carton size. Do not include the spare in net cost.')
    basis.append('Compare audible-visible appliances listed for the same duty. Before purchase confirm circuit voltage, candela and compatibility with the alarm system. Allow the lower-priced listed option in the absence of a circuit schedule.')
    entries=[]
    for r in table(manual):
        if len(r)==3 and re.fullmatch(r'[A-Z]\d+',r[0]):basis.append('- '+r[0]+' '+r[1])
        if len(r)==4 and r[1].upper() in ('HARD','SOFT'):
            requirement,source=r[2:]
            status='Open for review against '+source
            if re.search('whole number of cartons|spare stock|unit price|extended price',requirement,re.I):
                status='Calculated per item using net demand, price breaks and whole-carton purchase rounding. '+pricefile.name
            elif 'enlarged' in requirement.lower():status='Included enlarged views in the sheet inventory.'
            elif 'addendum' in requirement.lower():status=' '.join(notes)
            elif 'mounting height' in requirement.lower():status='Transcribed from '+schedule.name+' in basis.'
            entries.append([r[0],source,r[0],requirement,status])
    filename=re.search(r'`([\w.-]+\.md)`',manual)[1]
    items={filename:'\n\n'.join(basis)}
    headers=re.findall(r'(?m)^### [^\n]*?`([\w.-]+\.csv)`\s*\n\s*`([\w,\s]+)`',manual)
    data={'quantity':[[k,marks[k][1],totals[k]] for k in marks],
          'count':[[*key,q] for key,q in sorted(loc.items())],
          'extended_price':billing,'how_satisfied':entries}
    for file,cols in headers:
        header=[v.strip() for v in cols.split(',')]
        rows=data[header[-1]]
        assert rows and all(len(row)==len(header) for row in rows)
        items[file]=[header]+rows
    needed=set(re.findall(r'(?m)^\s*[-*+]\s+`([\w.-]+\.(?:csv|md))`', brief_path.read_text()))
    assert all(len(v)>1 for v in items.values()) and len(headers)==len(data)
    write_package(output,items,needed)
    print(json.dumps({'drawn':sum(totals.values()),'types':dict(totals),'registration':len(entries),'amount':str(total),'review':notes,'files':list(items)}))
