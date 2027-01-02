# Copyright 2027 Datum Check contributors. Apache-2.0.
"""One live but displaced row reference per trial. Mutations stay in memory."""
from test_formula import data,ET,ZipFile,BytesIO,Counter,re,rewrite
from inspect_archive import check_part, reference_outliers
from proof import series_note
from contextlib import redirect_stdout
import io,sys
from test_outputs import load,Path

def messages(name,body):
    output=io.StringIO()
    with redirect_stdout(output):check_part(name,body)
    return series_note({'output':output.getvalue()})

def trials():
    count=Counter()
    baseline=load(Path(sys.argv[1])) if len(sys.argv)>1 else None
    for name,body in data():
        count['workbooks']+=1
        assert 'nearby formulas' not in messages(name,body)
        with ZipFile(BytesIO(body)) as z:
            for part in z.namelist():
                if not part.startswith('xl/worksheets/') or not part.endswith('.xml'):continue
                sheet=ET.fromstring(z.read(part))
                occupied={c.get('r') for c in sheet.iterfind('.//{*}c')}
                assert not list(reference_outliers(sheet))
                for cell in sheet.iterfind('.//{*}c'):
                    node=cell.find('{*}f')
                    if node is None or not node.text:continue
                    count['formulas']+=1
                    saved=node.text
                    hit=re.search(r'([A-Z]{1,3})([0-9]+)',saved)
                    if not hit or '!' in saved[:hit.start()]:continue
                    before=int(hit[2])
                    after=next((i for i in (before+1,before-1) if hit[1]+str(i) in occupied),None)
                    if not after:continue
                    node.text=saved[:hit.start(2)]+str(after)+saved[hit.end(2):]
                    count['trials']+=1
                    if baseline:
                        with redirect_stdout(io.StringIO()) as output:
                            baseline.check_formulas(sheet,part,{'markups'})
                        count['prior alerts']+=int(bool(output.getvalue()))
                    count['two-sided']+=int(bool(list(reference_outliers(sheet,edges=False))))
                    flags=list(reference_outliers(sheet))
                    if flags:
                        assert flags==[(cell.get('r'),1,after,before)],flags
                        if not count['detected']:
                            changed=rewrite(body,part,ET.tostring(sheet))
                            note=messages(name,changed)
                            assert cell.get('r') in note and f'suggest row {before}' in note
                        count['detected']+=1
                    node.text=saved
    print(count)
    assert count['trials']>0 and count['detected']>=count['two-sided']>0

def controls():
    def alerts(pattern,change=None):
        sheet=ET.Element('worksheet')
        for n in range(2,11):
            c=ET.SubElement(sheet,'c',r=f'G{n}')
            ET.SubElement(c,'f').text=(change if change and n==6 else pattern).format(n)
        return list(reference_outliers(sheet))
    for formula in ('B{0}*Rates!$D$4','B{0}*Rates!D{0}','SUM(B{0}:D{0})','B{0}+1'):
        assert not alerts(formula)
    assert alerts('B{0}*Rates!$D$4','B{0}*Rates!$D$5')==[('G6',2,5,4)]
    assert alerts('B{0}*Rates!D{0}','B{0}*Rates!D9')==[('G6',2,9,6)]
    for exception in ('B6*Other!D5','B6*Rates!D6+2','B6*Rates!D6/2','"B6*Rates!D5"','[Book]Rates!D4','B9*Rates!D8'):
        assert not alerts('B{0}*Rates!D{0}',exception)
    # Deliberate exceptions are indistinguishable from mistakes by pattern.
    # The result must stay advisory, never a reason to overwrite the file.
    assert alerts('B{0}*Rates!D2','B6*Rates!D3')==[('G6',2,3,2)]
    assert not series_note({'output':'Review formula row bad path A6 1 5 6'})
if __name__=='__main__':
    controls()
    trials()
