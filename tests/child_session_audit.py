"""Audit only observed child tool events; no inference or model calls."""
import json, re, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
import os, shutil
CLI=os.environ.get('OPENCODE_CLI') or shutil.which('opencode') or shutil.which('opencode-cli') or 'opencode'
REQUIRED={
 'analyze-context': ['docs/M04-WORKFLOWS.md','knowledge/standards/educational-context.md','knowledge/standards/intellectual-activity.md','knowledge/methodology/INDEX.md','knowledge/methodology/alignment.md','knowledge/methodology/bloom.md'],
 'identify-ai-opportunities':['docs/M04-WORKFLOWS.md','knowledge/scenarios/INDEX.md','knowledge/methodology/tpack.md','knowledge/methodology/unesco.md','knowledge/methodology/samr.md'],
 'design-learning-task':['docs/M04-WORKFLOWS.md','knowledge/standards/intellectual-activity.md','knowledge/methodology/INDEX.md','knowledge/methodology/alignment.md','knowledge/methodology/bloom.md','knowledge/methodology/icap.md','knowledge/methodology/aias.md','knowledge/scenarios/INDEX.md'],
 'design-assessment':['knowledge/standards/intellectual-activity.md','knowledge/standards/methodical-standard.md','knowledge/standards/review-rubric.md','knowledge/methodology/assurance.md'],
 'review-learning-task':['docs/M04-WORKFLOWS.md','knowledge/standards/review-rubric.md','knowledge/standards/intellectual-activity.md','knowledge/methodology/INDEX.md','knowledge/methodology/alignment.md','knowledge/methodology/icap.md','knowledge/methodology/aias.md','knowledge/methodology/assurance.md','knowledge/methodology/bloom.md']}
ROLE_SKILL={'analyst':'analyze-context','designer':'design-learning-task','reviewer':'review-learning-task'}
COMMON_READS=['docs/M09-SKILL-CONTRACTS.md', 'docs/M09.1-UNCERTAINTY-PROTOCOL.md', 'knowledge/methodology/RULES.json', 'knowledge/INDEX.md']
ROLE_READS={'coordinator': ['knowledge/INDEX.md', 'knowledge/standards/methodical-standard.md', 'knowledge/standards/educational-context.md', 'knowledge/standards/teaching-consultation.md', 'docs/M04-WORKFLOWS.md', 'docs/METHODOLOGICAL-RATIONALE.md'], 'analyst': ['docs/M04-WORKFLOWS.md', 'knowledge/standards/educational-context.md', 'knowledge/standards/intellectual-activity.md', 'knowledge/methodology/INDEX.md', 'knowledge/methodology/alignment.md', 'knowledge/methodology/bloom.md', 'knowledge/standards/methodical-standard.md'], 'designer': ['docs/M04-WORKFLOWS.md', 'knowledge/standards/intellectual-activity.md', 'knowledge/methodology/INDEX.md', 'knowledge/methodology/alignment.md', 'knowledge/methodology/bloom.md', 'knowledge/methodology/icap.md', 'knowledge/methodology/aias.md', 'knowledge/scenarios/INDEX.md', 'knowledge/standards/methodical-standard.md'], 'reviewer': ['docs/M04-WORKFLOWS.md', 'knowledge/standards/review-rubric.md', 'knowledge/standards/intellectual-activity.md', 'knowledge/methodology/INDEX.md', 'knowledge/methodology/alignment.md', 'knowledge/methodology/icap.md', 'knowledge/methodology/aias.md', 'knowledge/methodology/assurance.md', 'knowledge/methodology/bloom.md', 'knowledge/standards/methodical-standard.md']}
SKILL_ROLES={'coordinator': ['clarify-teaching-request'], 'analyst': ['analyze-context', 'identify-ai-opportunities'], 'designer': ['design-learning-task', 'design-assessment'], 'reviewer': ['review-learning-task']}
REQUIRED['clarify-teaching-request']=['knowledge/standards/teaching-consultation.md', 'knowledge/standards/educational-context.md']

def relpath(value):
 try:
  p=Path(value); p=p if p.is_absolute() else ROOT/p
  return p.resolve().relative_to(ROOT.resolve()).as_posix()
 except (ValueError,TypeError,OSError): return str(value)
def inspect_export(data, role):
 read=set(); errors=[]; skill_errors=[]; execution_errors=[]; loaded=set(); answer_texts=[]
 for m in data.get('messages',[]):
  if m.get('type')=='assistant' and m.get('finish')=='error': execution_errors.append('assistant_error')
  if m.get('type')=='idle' and m.get('outcome') in ('failed','interrupted'): execution_errors.append('idle_'+m['outcome'])
  if m.get('type')=='assistant': answer_texts.extend(c.get('text','') for c in m.get('content',[]) if c.get('type')=='text')
  for item in m.get('content',[]):
   if item.get('type')!='tool': continue
   name=item.get('name'); state=item.get('state') or {}; inp=state.get('input') or {}; status=state.get('status')
   if name=='read':
    path=relpath(inp.get('path',''))
    if status=='completed': read.add(path)
    elif status=='error': errors.append({'tool':'read','path':path,'error_type':(state.get('error') or {}).get('type','unknown') if isinstance(state.get('error'),dict) else 'unknown'})
   if name=='skill' and status=='completed': loaded.add(inp.get('id'))
   elif name=='skill' and status=='error': skill_errors.append(inp.get('id','unknown'))
 expected_skill=ROLE_SKILL.get(role); missing_skills=[] if not expected_skill or expected_skill in loaded else [expected_skill]
 if role=='designer' and 'design-learning-task' in loaded and 'design-assessment' not in loaded: missing_skills.append('design-assessment')
 needed=set(COMMON_READS+ROLE_READS.get(role,[])) | {p for skill in loaded for p in REQUIRED.get(skill,[])}
 missing=sorted(needed-read)
 if ('design-learning-task' in loaded or 'identify-ai-opportunities' in loaded) and not any(re.fullmatch(r'knowledge/scenarios/[ST]\d{2}\.md', p) for p in read): missing.append('knowledge/scenarios/<выбранная карточка>.md')
 final=answer_texts[-1] if answer_texts else ''
 match=re.search(r'^\s*(?:[-*]\s*)?(?:\*\*)?`?status`?(?:\*\*)?\s*:\s*(?:\*\*)?\s*`?(complete|needs_clarification|partial|blocked)\b',final,re.I|re.M)
 reported=match.group(1).lower() if match else None
 valid_status=reported in ('complete','needs_clarification')
 return {'role':role,'skills':sorted(x for x in loaded if x),'reported_status':reported,'missing_skills':missing_skills,'skill_errors':skill_errors,'execution_errors':execution_errors,'read_errors':errors,'missing_required_reads':missing,'passed':valid_status and not(errors or skill_errors or execution_errors or missing or missing_skills)}
def child_ids(events):
 ids={}
 for event in events:
  role=event.get('agent')
  if not role: continue
  candidates=[]
  if event.get('sessionID'): candidates.append(event['sessionID'])
  candidates.extend(re.findall(r'ses_[A-Za-z0-9]+',str(event.get('output_prefix',''))))
  for sid in candidates:
   if sid in ids and ids[sid]!=role: raise ValueError('Один ID указан для разных ролей')
   ids[sid]=role
 return ids
def audit_calls(events, exporter, parent_id=None):
 calls=[e for e in events if e.get('agent') and e.get('status')=='completed']; ids=child_ids(calls)
 missing_ids=[{'call_index':i,'role':e['agent']} for i,e in enumerate(calls) if not e.get('sessionID') and not re.search(r'ses_[A-Za-z0-9]+',str(e.get('output_prefix','')))]
 children=[]; export_errors=[]
 for sid,role in ids.items():
  try:
   data=exporter(sid)
   if data.get('info',{}).get('agent') != role: raise ValueError('роль сессии не совпадает')
   if parent_id and data.get('info',{}).get('parentID') != parent_id: raise ValueError('сессия не является дочерней')
   summary=inspect_export(data,role); summary['sessionID']=sid; children.append(summary)
  except Exception as e: export_errors.append({'sessionID':sid,'role':role,'error':type(e).__name__})
 return {'children':children,'missing_child_ids':missing_ids,'export_errors':export_errors,'passed':bool(calls) and not missing_ids and not export_errors and all(c['passed'] for c in children)}
def export_child(sid):
 p=subprocess.run([CLI,'session','export','--standalone',sid],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=45,check=True)
 return json.loads(p.stdout.decode('utf-8-sig'))
if __name__=='__main__':
 data=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
 for item in data:
  a=audit_calls(item.get('calls',[]),export_child,item.get('session')); print(json.dumps({'route':item.get('route'),'audit':a},ensure_ascii=False))
