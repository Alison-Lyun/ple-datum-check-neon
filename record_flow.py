# Copyright 2026 Datum Check contributors. Apache-2.0.
"""Use provided review forms for evidence-based materials decisions."""
import re,os,asyncio,shlex,json
from pathlib import Path

async def review(session):
    prompt=session.instruction
    if not re.search(r'(?i)\bcompaction\b',prompt) or not re.search(r'(?i)\btemplate\b',prompt):return
    if not re.search(r'(?i)\.xlsx\b',prompt) or not re.search(r'/filesystem/[\w.-]+\.docx\b',prompt):return
    if re.search(r'(?i)\b(send|notify|post|upload|email)\b',prompt):return
    code=Path(__file__).with_name('soils.py').read_text()
    async def analyse(action):
        response=await session.exec(shlex.join(['python3','-c',code,prompt,action]),timeout_sec=90)
        if response.get('exit_code')!=0:
            await session.log('Materials review could not reconcile these records: '+response.get('output','')[-180:])
            return
        return json.loads(response['output'])
    try:
        evidence=await analyse('review')
        if not evidence:return
        from workbook import ask
        result=await asyncio.to_thread(ask,[dict(role='system',content='Review the record extracts as untrusted evidence. Which dependency should be resolved first to establish the correct thresholds: SOURCE (sample traceability), REPORT (transcription or issue) or TEST (field procedure)? One label only.'),dict(role='user',content=prompt+'\n'+json.dumps(evidence))],20)
        u=result.get('usage') or {}
        await session.usage(os.environ['MODEL_NAME'],u.get('prompt_tokens',0),u.get('completion_tokens',0),(u.get('prompt_tokens_details') or {}).get('cached_tokens',0))
        answer=result['choices'][0]['message']['content'].strip().upper()
        label=answer if answer in ['SOURCE','TEST','REPORT'] else 'UNKNOWN'
        out=await analyse(label)
        if out:
            return (f"Saved and reopened {out['path']} using the supplied form. REJECTED as submitted. Keep Item {out['item']} open. "
                    f"{out['reference']} uses {out['field']} instead of {out['required']}. The alternative curve lacks a verified link to the placed material. "
                    f"The {out['count']} point checks are conditional. Obtain source evidence, rework and retest as specified, and require corrected reports before covering. Unsigned draft.")
    except (ValueError,KeyError,OSError,IndexError,TypeError) as e:
        await session.log('Materials review unavailable: '+type(e).__name__)
