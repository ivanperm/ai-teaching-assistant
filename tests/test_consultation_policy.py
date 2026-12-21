import hashlib
import json
import unittest
from pathlib import Path

from consultation_policy import TOOLS, audit_events, plan, public_violations
from test_runtime_configuration import ROOT, load


class ConsultationPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = json.loads((ROOT / 'tests/consultation-regressions.json').read_text(encoding='utf-8'))['cases']

    def test_scenario_policy_expectations(self):
        self.assertEqual(len({x['id'] for x in self.cases}), len(self.cases))
        for case in self.cases:
            with self.subTest(case=case['id']):
                self.assertEqual(plan(case['decision']), case['expected_plan'])
                self.assertEqual(public_violations(case['expected_reply']), [])
                if case['expected_plan'] in {'reject','clarify_scope','collect_context','dialogue'}:
                    self.assertEqual(TOOLS[case['expected_plan']], set())
                if case.get('expected_agents'):
                    self.assertEqual(case['expected_agents'][-1], 'reviewer')

    def test_no_read_skill_or_child_before_gate(self):
        for name in ['read','skill','subagent']:
            self.assertTrue(audit_events([{'type':'message','turn':'one'}, {'type':'tool','turn':'one','name':name}]))
        for case in self.cases:
            events=[{'type':'message','turn':'one'}, {'type':'admission','turn':'one','decision':case['decision']}]
            for name in ['read','skill','subagent']:
                errors=audit_events(events+[{'type':'tool','turn':'one','name':name}])
                self.assertEqual(not errors, name in TOOLS[case['expected_plan']])

    def test_new_message_never_reuses_previous_admission(self):
        ready={'scope':'in','work':'design','missing_decisive':[],'output_scope':'scenario'}
        previous=[{'type':'message','turn':'one'}, {'type':'admission','turn':'one','decision':ready}, {'type':'tool','turn':'one','name':'read'}]
        for name in ['read','skill','subagent']:
            self.assertTrue(audit_events(previous+[{'type':'message','turn':'two'}, {'type':'tool','turn':'two','name':name}]))
            self.assertTrue(audit_events(previous+[{'type':'message','turn':'two'}, {'type':'admission','turn':'one','decision':ready}, {'type':'tool','turn':'two','name':name}]))
        self.assertFalse(audit_events(previous+[{'type':'message','turn':'two'}, {'type':'admission','turn':'two','decision':{'scope':'out'}}]))

    def test_missing_or_malformed_decision_cannot_delegate(self):
        self.assertTrue(audit_events([{'type':'message','turn':'unclassified'}]))
        for decision in [None, {}, {'scope':'in'}, {'scope':'in','work':'design'},
                         {'scope':'in','work':'design','missing_decisive':'none','output_scope':'scenario'},
                         {'scope':'in','work':'design','missing_decisive':[None],'output_scope':'scenario'}]:
            self.assertNotEqual(plan(decision),'route')

    def test_public_contract_leaks_detected_but_links_preserved(self):
        for text in ['review_status: partial', 'status: complete', 'MS-01: UNKNOWN',
                     'Основание CA-01', 'Читай knowledge/methodology/alignment.md',
                     'Фактический результат субагента (ses_test)']:
            self.assertTrue(public_violations(text),text)
        self.assertFalse(public_violations('Не удалось завершить независимую проверку.'))
        self.assertFalse(public_violations('[Конструктивное согласование](knowledge/methodology/alignment.md)'))
        self.assertTrue(public_violations('[knowledge/methodology/alignment.md](knowledge/methodology/alignment.md)'))

    def test_technical_configuration_and_role_metadata_unchanged(self):
        old=json.loads((ROOT/'tests/consultation-change-baseline.json').read_text(encoding='utf-8'))
        for path,record in old['files'].items():
            data,_=load(ROOT/path)
            self.assertEqual(data,record['frontmatter'],path)
        for path,digest in old['technical_files'].items():
            self.assertEqual(hashlib.sha256((ROOT/path).read_bytes()).hexdigest(),digest,path)

    def test_prompt_budget_and_coordinator_stage_order(self):
        old=json.loads((ROOT/'tests/consultation-change-baseline.json').read_text(encoding='utf-8'))
        after=sum(len(load(ROOT/path)[1]) for path in old['files'])
        self.assertLessEqual(after,sum(x['body_chars'] for x in old['files'].values()))
        _,body=load(ROOT/'.opencode/agents/coordinator.md')
        self.assertLess(body.index('## Допуск каждого сообщения'),body.index('## Контекст и глубина'))
        self.assertLess(body.index('## Контекст и глубина'),body.index('## Выполнение маршрута'))


if __name__ == '__main__':
    unittest.main()
