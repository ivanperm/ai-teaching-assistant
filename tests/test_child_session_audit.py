import unittest
from child_session_audit import REQUIRED, COMMON_READS, ROLE_READS, audit_calls, inspect_export

def tool(name, value, status='completed'):
 key='id' if name=='skill' else 'path'
 return {'type':'tool','name':name,'state':{'status':status,'input':{key:value},'error':{'type':'permission.rejected'} if status=='error' else None}}
def export(role,skills,reads,errors=()):
 return {'info':{'agent':role},'messages':[{'type':'assistant','content':[*(tool('skill',s) for s in skills),*(tool('read',p) for p in reads),*(tool('read',p,'error') for p in errors),{'type':'text','text':'status: complete'}]}]}
class ChildAuditTests(unittest.TestCase):
 def test_all_required_sources_read(self):
  skills=['design-learning-task','design-assessment']; reads=set(sum((REQUIRED[s] for s in skills),[])+COMMON_READS+ROLE_READS['designer']); reads.add('knowledge/scenarios/S01.md')
  result=inspect_export(export('designer',skills,reads),'designer'); self.assertTrue(result['passed'],result)
 def test_prior_wrong_paths_and_missing_standards_fail(self):
  skills=['design-learning-task','design-assessment']; reads=set(sum((REQUIRED[s] for s in skills),[])+COMMON_READS+ROLE_READS['designer']); reads.remove('knowledge/standards/review-rubric.md'); reads.add('knowledge/scenarios/S01.md')
  result=inspect_export(export('designer',skills,reads,['knowledge/methodology/review-rubric.md']),'designer')
  self.assertFalse(result['passed']); self.assertIn('knowledge/standards/review-rubric.md',result['missing_required_reads']); self.assertEqual(len(result['read_errors']),1)
 def test_missing_child_id_and_export_failure_fail_closed(self):
  result=audit_calls([{'agent':'reviewer','status':'completed','output_prefix':'no id'}],lambda _: {})
  self.assertFalse(result['passed']); self.assertEqual(result['missing_child_ids'][0]['role'],'reviewer')
  result=audit_calls([{'agent':'reviewer','status':'completed','output_prefix':'ses_ABC1'}],lambda _: (_ for _ in ()).throw(RuntimeError()))
  self.assertFalse(result['passed']); self.assertEqual(result['export_errors'][0]['error'],'RuntimeError')
 def test_unrelated_child_session_fails(self):
  data=export('reviewer',['review-learning-task'],REQUIRED['review-learning-task']+COMMON_READS+ROLE_READS['reviewer']); data['info']['parentID']='different'; result=audit_calls([{'agent':'reviewer','status':'completed','output_prefix':'ses_ABC1'}],lambda _: data,'expected'); self.assertFalse(result['passed']); self.assertEqual(result['export_errors'][0]['error'],'ValueError')
 def test_partial_or_missing_status_fails(self):
  skills=['review-learning-task']; reads=REQUIRED['review-learning-task']+COMMON_READS+ROLE_READS['reviewer']; data=export('reviewer',skills,reads); data['messages'][0]['content'][-1]['text']='status: partial'; self.assertFalse(inspect_export(data,'reviewer')['passed']); data['messages'][0]['content'][-1]['text']='no explicit status'; self.assertFalse(inspect_export(data,'reviewer')['passed'])
 def test_missing_required_skill_fails(self):
  result=inspect_export(export('reviewer',[],[]),'reviewer'); self.assertFalse(result['passed']); self.assertIn('review-learning-task',result['missing_skills'])
if __name__=='__main__': unittest.main()
