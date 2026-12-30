# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Use model judgment for open requests for evidence, separately from measured findings."""
import re

def checklist(text):
    result=[]
    for line in text.splitlines():
        item=line.strip(' -•*')
        if not re.match(r'^(?:Obtain|Check|Confirm|Verify|Request|Compare|Document|Record|Reconcile) ',item):continue
        if not 35<len(item)<240 or re.search(r'\d|[{}#<>]|(?i:sign|approve|certif|proven|conforms|compliant|guarantee|authoriz)',item):continue
        if not re.search('(?i)flow|solver|spectrum|mesh|hardware|clock|timing|time|cost|partition|core|convergen|courant|probe|closure|inlet|turbulen|radiat|heat|resolution|sampling|wall',item):continue
        if item not in result:result.append(item)
    return result[:4]

def insert(text,model):
    checks=checklist(model)
    if not checks:return text
    mark='## Review and stamp boundary'
    return text.replace(mark,'## Additional checks before release\n'+'\n'.join('- '+x for x in checks)+'\n'+mark)
