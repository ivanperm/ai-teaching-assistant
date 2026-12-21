import fnmatch,hashlib,json,re,unittest
from pathlib import Path
import yaml
from child_session_audit import ROOT,REQUIRED,COMMON_READS,ROLE_READS,SKILL_ROLES

def load(path):
 text=path.read_text(encoding='utf-8'); _,front,body=text.split('---',2)
 return yaml.safe_load(front),body

def effect(rules,action,resource):
 value='ask'
 for rule in rules:
  if fnmatch.fnmatchcase(action,rule['action']) and fnmatch.fnmatchcase(resource,rule['resource']): value=rule['effect']
 return value
class RuntimeConfigurationTests(unittest.TestCase):
 def test_all_roles_skills_and_paths(self):
  self.assertEqual(len(list((ROOT/'.opencode/agents').glob('*.md'))),4)
  self.assertEqual(len(list((ROOT/'.opencode/skills').glob('*/SKILL.md'))),6)
  for role,skills in SKILL_ROLES.items():
   data,body=load(ROOT/'.opencode/agents'/f'{role}.md')
   self.assertEqual(data['name'],role);self.assertTrue(data['description']);self.assertEqual(data['mode'],'primary' if role=='coordinator' else 'subagent')
   self.assertNotIn('model',data)
   for path in COMMON_READS+ROLE_READS[role]: self.assertIn(path,body);self.assertTrue((ROOT/path).is_file(),path)
   for skill in skills:
    meta,text=load(ROOT/'.opencode/skills'/skill/'SKILL.md'); self.assertEqual(meta['name'],skill);self.assertTrue(meta['description'])
    for path in REQUIRED[skill]+COMMON_READS: self.assertIn(path,text);self.assertTrue((ROOT/path).is_file(),path);self.assertEqual(effect(data['permissions'],'read',path),'allow',(role,path))
 def test_all_file_mentions_and_no_directory_navigation(self):
  for path in list((ROOT/'.opencode/agents').glob('*.md'))+list((ROOT/'.opencode/skills').glob('*/SKILL.md')):
   _,text=load(path)
   for target in re.findall(r'(?:knowledge|docs|contexts|examples|materials)/[A-Za-z0-9_./-]+\.(?:md|json)',text): self.assertTrue((ROOT/target).is_file(),(path,target))
   self.assertIn('Не запрашивай содержимое каталогов',text)
   self.assertNotIn('индекс и выбранные карточки knowledge/scenarios/',text)
   for filename in re.findall(r'(?<![/\w.-])([A-Za-z][A-Za-z0-9_-]*\.(?:md|json))',text):
    self.assertEqual(filename,'INDEX.md',(path,'bare filename',filename))
 def test_permissions_match_role_contract(self):
  for role,skills in SKILL_ROLES.items():
   data,_=load(ROOT/'.opencode/agents'/f'{role}.md'); rules=data['permissions']
   self.assertEqual(rules[0],{'action':'*','resource':'*','effect':'deny'})
   for action in ['edit','shell','webfetch','websearch','external_directory','execute','unknown_mcp_tool']:
    self.assertEqual(effect(rules,action,'*'),'deny',(role,action))
   for directory in ['.','knowledge','docs','knowledge/methodology']: self.assertEqual(effect(rules,'read',directory),'deny')
   for skill in REQUIRED: self.assertEqual(effect(rules,'skill',skill),'allow' if skill in skills else 'deny')
   for target in ['analyst','designer','reviewer','general','unknown']:
    self.assertEqual(effect(rules,'subagent',target),'allow' if role=='coordinator' and target in ('analyst','designer','reviewer') else 'deny')
 def test_methodical_baseline_unchanged(self):
  baseline=json.loads((ROOT/'docs/M09-BASELINE.json').read_text(encoding='utf-8-sig'))['files']
  for path,digest in baseline.items(): self.assertEqual(hashlib.sha256((ROOT/path).read_bytes()).hexdigest(),digest,path)
if __name__=='__main__': unittest.main()
