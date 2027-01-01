# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Offline prompt pairs. Supply a local completion function returning plain text."""
from xml.etree import ElementTree as ET
from inspect_archive import check_formulas

def examples():
    for i,tab in enumerate(['Rates','Site Fees','Materials','Tax Rules','Charges','Unit Costs','Labor','Hourly Wages']):
        row=3+i
        where='G'+str(row)
        title="'"+tab+"'" if ' ' in tab else tab
        def series(n):return 'G'+str(n)+'=F'+str(n)+'*'+title+'!B'+str(n)
        expected=series(row)
        broken=expected.replace(title+'!', '#REF!' if i%4<2 else 'Payout!')
        tree=ET.Element('worksheet')
        rows=[series(n) if n!=row else broken for n in range(2,13)]
        for value in rows:
            addr,expr=value.split('=')
            ET.SubElement(ET.SubElement(tree,'c',r=addr),'f').text=expr
        try:check_formulas(tree,'xl/worksheets/sheet2.xml',{tab.casefold(),'summary'})
        except ValueError as e:diagnostic=str(e)
        else:raise AssertionError
        assert 'suggest '+expected+'.' in diagnostic
        text=f'Repair a local estimate workbook. Tabs: {tab}, Summary. Multiply quantity F by price in column B of {tab} at the same row. Copy the exact style of adjacent formulas. Reply only with the single corrected cell assignment, e.g. D3=A3*Inputs!B3. Summary contains: '+', '.join(rows)
        yield expected,[text,text+'\nAudit: '+diagnostic.split('; adjacent rows')[0],text+'\nAudit: '+diagnostic]

def compare(complete):
    scores=[0,0,0]
    for expected,prompts in examples():
        for j,prompt in enumerate(prompts):
            scores[j]+=int(complete(prompt).strip()==expected)
    return scores

if __name__=='__main__':
    print('synthetic formula cases',len(list(examples())))
