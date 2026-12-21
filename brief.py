# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Render an adverse numeric comparison without using free prose for the decision."""
import re

def decision(records):
    if not isinstance(records,str):return ''
    events=re.findall(r'^Governing first event = (.+?)[.] Interpolated prediction (.+?), (inside|outside) the permitted error band[.]',records,re.M)
    if not events or not any(row[2]=='outside' for row in events):return ''
    if len(events)>1:return 'Hold for review. The comparisons include an out-of-band result. Establish which procedure and test control before relying on any one prediction.'
    key,compare,_=events[0]
    return (f'Hold for review. The governing comparison for {key} is outside the permitted error band ({compare}). '
            'The predicted event time does not meet the specified tolerance. Withhold any claim of demonstrated agreement. '
            'Limit the finding to the tested configuration and conditions.')

def assemble(head,body,records):
    finding=decision(records)
    if not finding:return '\n'.join(head+body)
    index=head.index('## Quantitative checks')
    output=head[:index]+['## Decision',finding]+head[index:]
    # Leave unsupported machine-written dispositions out of the decision section.
    claim=re.compile(r'(?i)\b(?:validat(?:e[sd]?|ing)|fidelit\w+|pass(?:ed|es)?|clos(?:e[sd]?|ure)|sign[ -]?off|signed off|approve[ds]?|accepted|compliant|certifies|proceed|ready for|meets? (?:the|all)|confirmed|satisf\w+|launch|clear(?:ed|s)? for)\b')
    pending=[]
    total=0
    for line in body:
        line=line.strip().replace('**','')
        if not line:continue
        if line.startswith('#'):
            pending=[line]
            continue
        keep=[]
        for sentence in re.split(r'(?<=[.!?])\s+(?=[A-Z])',line):
            if claim.search(sentence):continue
            if re.search(r'(?i)\b(?:status|disposition|approval)\b.*\b(?:yes|closed|approved|complete)\b',sentence):continue
            if len(sentence)>=12:keep.append(sentence)
        text=' '.join(keep)
        if not text or total+len(text)>2250:continue
        if pending and not claim.search(pending[0]):output+=pending
        pending=[]
        output.append(text);total+=len(text)
    output+=['## Communication for review',finding+' An uncertainty estimate describes the strength of the comparison. It does not waive the acceptance requirement. Do not extend the conclusion to a different exposure without separate evidence.']
    return '\n'.join(output)
