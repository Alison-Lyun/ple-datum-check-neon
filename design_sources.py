# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Tie performance choices to their applicable section rather than the entire manual."""
def source_ledger(out,base):
    sources=table(base,'*Transmittal*.xlsx')
    def current(code):
        return next((code+' '+str(rev) for doc,rev,_,status in sources if doc.startswith(code+' ') and status.startswith('current')),code)
    utility=single(base,'UP*Rev*.pdf')
    name=utility.stem.split('_')[0]
    service=extract(base,utility.name)
    fault,source_ratio,kva,volts,z,ratio=floats(r'([\d.]+) MVA, X/R = ([\d.]+).*?(\d+) kVA, (\d+)Y.*?Z = ([\d.]+) %, X/R = ([\d.]+)',service)
    out.service=f"Use {current(name)}: {fault:g} MVA primary fault level, X/R = {source_ratio:g}. Model the {kva:g} kVA transformer with {volts:g} V secondary, impedance {z:g} percent and X/R = {ratio:g}."
    years,=floats(r'(\d+) years of power system study experience',out.spec['3.5'])
    hours=max(floats(r'(\d+) hours at full load',t)[0] for t in [out.rule['10.2'],out.opr['5.5']])
    kw,kvar,dip,delay=out.gen
    for num,title in out.scope.items():
        def add(doc,ref,what,val):out.register(doc,ref,what,val,num)
        def local(ref,what,val):add(current('IES-26'),ref,what,val)
        def contract(ref,what,val):add('SOW',ref,what,val)
        def owner(ref,what,val):add(current('OPR'),ref,what,val)
        def practice(ref,what,val):add('UFC 3-501-01',ref,what,val)
        def interiors(ref,what,val):add('UFC 3-520-01 Change 1',ref,what,val)
        contract('3.1','Procurement and service','Army design-bid-build')
        contract('3.6','Submittal classification','G reviewer codes per Table 2')
        contract('3.7','Record data','01 78 23 and 01 78 24.00 10')
        contract('3.9','Section supplied',title)
        local('9.1','Independent acceptance','NETA ATS, NETA Level III lead')
        if any(word in title for word in ['STUDIES','DISTRIBUTION','SWITCHBOARD']):
            add(current(name),'Available three-phase fault', 'Utility primary',f'{fault:g} MVA, X/R = {source_ratio:g}')
            add(current(name),'Service transformer', 'Secondary source',f'{kva:g} kVA, {volts:g} V, Z = {z:g}%, X/R = {ratio:g}')
            add('DD-03','1','Use revised transformer rating',f'{kva:g} kVA')
            add('DD-03','2','Reject preliminary fault results','Recalculate SCB-01 Table 2')
            contract('3.4','Bus withstand','Full short-circuit current from the revised service')
            add('SCB-01 Rev 1','3','Interrupting rating','Next standard rating at or above available fault')
            interiors('3-2.11','Minimum interrupting capacity','14 kA at 480 V, 10 kA at 208 V')
        if 'STUDIES' in title:
            contract('3.5','Study engineer','Registered professional engineer, '+str(int(years))+' years, signed and sealed')
            contract('3.5','Protective device settings','Contractor studies using as-built data for both sources, DOR review')
            contract('3.5','Source configurations',out.spec['3.5'].split('scope: ')[-1].split('. ')[0])
            contract('3.5','Selective coordination','Electronic-trip breakers')
            add('SCB-01 Rev 1','2','Design rating calculation','Three-phase bolted fault at 1.0 per-unit prefault voltage')
            add('SCB-01 Rev 1','4','Utility rating calculation only','Utility fault plus four times upstream-relevant 480 V motor full-load current')
            contract('3.5','Study scope','Utility transformer secondary through all 480 V and 208 V buses')
            local('9.2','Model delivery',out.rule['9.2'])
            practice('3-2.4','Short circuit analysis','IEEE 3002.3')
            practice('3-2.5','Selective coordination','Final coordination based on as-built configuration')
            practice('3-2.6','Arc flash analysis','IEEE 1584, IEEE 1584.1 and NFPA 70E')
            practice('3-2.6 b','Dual settings','Evaluate both line and bus sides, normal and maintenance')
            practice('3-2.6 c','Low voltage working distance','18 in')
            practice('3-2.6','Incident energy design goal','8 cal/cm2 or less')
            practice('2-1.10','Arc flash warning labels','Apply labels reflecting final protective settings')
        else:
            contract('3.4','Seismic restraint','Delegated design by a registered professional engineer')
            local('7.2','Component importance','Ip 1.5 designated, 1.0 otherwise')
        if 'SWITCHBOARD' in title:
            interiors('3-2.4','Switchboard isolation','UL 891, NEMA PB 2, vertical steel barriers')
            owner('5.2','Arc energy reduction','Energy-reducing maintenance switching with local status indicator')
            local('8.1','Meter data','Modbus TCP, 15-minute intervals')
        if 'ENGINE-GENERATOR' in title:
            for clause,subject in [('10.1','Fuel'),('10.2','Minimum fuel storage'),('10.3','Noise'),('10.4','Emissions'),('10.5','Field test'),('10.7','Transient performance')]:
                local(clause,subject,out.rule[clause].split('These limits')[0])
            owner('5.5','On-site fuel at full load',f'{hours:g} hours')
            owner('6.2','Warranty',out.opr['6.2'])
            owner('6.3','Training',out.opr['6.3'])
            local('10.1','NFPA 110 designation',f'Class {hours:g}, Type 10, Level 1')
            add('GEN-1','Rated power factor','Rated standby power factor',f'{kw/kvar:g} lagging')
            add('GEN-1','Rating, standby','Engine and alternator',f'{kw:g} kW / {kvar:g} kVA')
            add('GSB-01 Rev 1','3','Voltage dip',f'{dip:g}% maximum per step')
            add('GSB-01 Rev 1','4','Recovery',f'{delay:g} seconds maximum')
            local('10.6','Optional standby transfer delay',f'{out.lag:g} seconds')
        if 'LIGHTING' in title:
            owner('5.6','Lighting design',out.opr['5.6'])
            for ref in ['11.1','11.2','11.3','11.5','11.7']:local(ref,'Lighting criteria',out.rule[ref][:220])
