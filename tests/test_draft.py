"""부분 초안의 출처 연결·형식·보호 규칙 및 실제 ASGI/Memory/로그 통합."""
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_projects as support
import test_memory as memory_support
from backend.agent.draft import build, DraftError
from backend.agent.memory import load
from backend.agent.llm import ModelError

SOURCE = {'source_id':'statistics:101:T1','kind':'statistics','title':'청년 고용률',
          'source_url':'https://kosis.kr/t1'}


def document():
    return {'title':'청년 지원 탐색 서비스','overview':'공공정보를 함께 찾아보는 서비스를 제안합니다.',
        'problem_hypothesis':'자료가 분산되어 있을 가능성을 검토합니다.','target_hypothesis':'청년 이용자를 가정합니다.',
        'ideas':[{'idea_id':f'I0{i}','title':f'아이디어 {i}','description':'관련 정보를 비교하는 방안을 제안합니다.',
                  'source_ids':[SOURCE['source_id']]} for i in range(1,4)],
        'selected_idea_id':'I01','selection_reason':'탐색 부담을 줄이는 방향을 먼저 검토합니다.',
        'requirements':[{'requirement_id':name,'description':'자료 조회 결과를 확인할 수 있게 합니다.',
                         'priority':'높음','source_ids':[SOURCE['source_id']],
                         'acceptance':'대표 요청에서 출처를 확인할 수 있습니다.'} for name in ['FR-01','NFR-01']],
        'follow_up':['문제 가설을 사용자 조사로 검토합니다.','자료의 의미적 관련성을 검토합니다.'],
        'planning':{'purpose_proposal':'자료 탐색을 돕는 방안을 제안합니다.','goals':['자료 출처를 함께 확인합니다.'],
            'source_reviews':[{'source_id':SOURCE['source_id'],'selection_reason_hypothesis':'대상 문제를 조사할 참고 후보입니다.','limitation':'실제 수치와 인과관계는 미확인입니다.'}],
            'idea_comparisons':[{'idea_id':f'I0{i}','value_proposal':'탐색을 돕는 제안입니다.','tradeoff':'사용자 조사와 구현 타당성 검토가 필요합니다.',
                'verification_question':'실제 대상에게 유용한지 확인해야 합니다.'} for i in range(1,4)],
            'expected_effects':[{'effect_hypothesis':'탐색 부담이 줄 수 있습니다.','verification_method':'같은 탐색 과제로 전후를 비교합니다.'}]},
        'analysis':{'service_comparisons':[],
                    'transitions':[{'asis_hypothesis':'자료 탐색에 어려움이 있을 수 있습니다.',
                        'tobe_proposal':'출처를 함께 제시하는 방안을 검토합니다.',
                        'verification_method':'사용자 탐색 과정을 관찰해 가설을 확인합니다.',
                        'source_ids':[SOURCE['source_id']]}]}}


class DraftRules(unittest.TestCase):
    def test_valid_document_is_labeled_and_links_come_from_sources(self):
        result = build(json.dumps(document()),[SOURCE])
        self.assertIn('사용자 미확정',result['markdown'])
        self.assertIn('WBS 미생성',result['markdown'])
        self.assertIn(SOURCE['source_url'],result['markdown'])
        self.assertEqual(result['source_ids'],[SOURCE['source_id']])
        self.assertFalse(result['user_confirmed'])

    def test_unknown_source_cannot_be_used(self):
        value = document()
        value['requirements'][0]['source_ids'] = ['invented:123']
        with self.assertRaises(DraftError) as error:
            build(json.dumps(value),[SOURCE])
        self.assertEqual(error.exception.code,'DRAFT_SOURCE_ERROR')

    def test_document_level_source_ids_are_validated(self):
        value = document()
        value['source_ids'] = [SOURCE['source_id']]
        self.assertEqual(build(json.dumps(value),[SOURCE])['document']['source_ids'],[SOURCE['source_id']])
        value['source_ids'] = ['invented:123']
        with self.assertRaises(DraftError) as error:
            build(json.dumps(value),[SOURCE])
        self.assertEqual(error.exception.code,'DRAFT_SOURCE_ERROR')

    def test_missing_fields_duplicate_ids_and_invalid_json_are_rejected(self):
        duplicate = document()
        duplicate['ideas'][2]['idea_id'] = 'I01'
        for value in ['not-json','{}',json.dumps(duplicate)]:
            with self.subTest(value=value),self.assertRaises(DraftError):
                build(value,[SOURCE])

    def test_model_cannot_add_urls_or_return_configured_secrets(self):
        for title in ['https://invented.invalid/path','javascript:alert(1)','SECRET_DRAFT_KEY']:
            value = document()
            value['title'] = title
            with self.subTest(title=title),patch.dict('os.environ',{'GMS_API_KEY':'SECRET_DRAFT_KEY'}),self.assertRaises(DraftError):
                build(json.dumps(value),[SOURCE])

    def test_html_and_markdown_from_generated_text_are_escaped(self):
        value = document()
        value['overview'] = '<script>alert(1)</script>\n# injected heading'
        result = build(json.dumps(value),[SOURCE])
        self.assertNotIn('<script>',result['markdown'])
        self.assertNotIn('\n# injected',result['markdown'])
        self.assertIn('\\# injected',result['markdown'])


class DraftApiTests(unittest.TestCase):
    setUp = support.ProjectTests.setUp
    tearDown = support.ProjectTests.tearDown
    call = support.ProjectTests.call
    create_project = support.ProjectTests.create
    chat = memory_support.MemoryTests.chat
    seed = memory_support.MemoryTests.seed

    def test_existing_sources_generate_draft_and_save_to_memory_and_log(self):
        _, project = self.create_project()
        self.seed(project)
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(document())}) as model, \
             patch('backend.agent.runtime.run_tool') as tool:
            status, result = self.chat(project,'기존 자료로 초안을 제안해줘',intent='draft')
        self.assertEqual(status,200)
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['draft']['document']['selected_idea_id'],'I01')
        self.assertTrue(result['draft']['constraints_passed'])
        self.assertEqual(model.call_count,1)
        tool.assert_not_called()
        saved, _ = load(project['project_id'],project['session_id'])
        self.assertEqual(saved['latest_draft']['document']['title'],document()['title'])
        self.assertEqual(self.call('GET','/plans')[1],[])
        events = self.call('GET','/logs/'+result['run_id'])[1]['events']
        self.assertTrue(any(event['event_type']=='DRAFT_GENERATED' for event in events))

    def test_missing_evidence_returns_no_draft(self):
        _, project = self.create_project()
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':'확인 자료가 없습니다.'}):
            result = self.chat(project,'기존 자료로 초안을 제안해줘',intent='draft')[1]
        self.assertIsNone(result['draft'])
        self.assertEqual(result['errors'][-1]['code'],'DRAFT_EVIDENCE_MISSING')

    def test_invalid_new_draft_preserves_latest_valid_draft(self):
        _, project = self.create_project()
        self.seed(project)
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(document())}):
            self.chat(project,intent='draft')
        before = deepcopy(load(project['project_id'],project['session_id'])[0]['latest_draft'])
        value = document()
        value['ideas'][0]['source_ids'] = ['invented:123']
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(value)}):
            result = self.chat(project,intent='draft')[1]
        self.assertEqual(result['status'],'partial')
        self.assertIsNone(result['draft'])
        self.assertEqual(load(project['project_id'],project['session_id'])[0]['latest_draft'],before)

    def test_draft_model_failure_keeps_previous_memory(self):
        _, project = self.create_project()
        self.seed(project)
        _, token = load(project['project_id'],project['session_id'])
        with patch('backend.agent.runtime.complete',side_effect=ModelError('GMS_TIMEOUT','모델 응답 지연')):
            result = self.chat(project,intent='draft')[1]
        self.assertEqual(result['status'],'partial')
        self.assertFalse(result['memory']['saved'])
        self.assertEqual(load(project['project_id'],project['session_id'])[1],token)

    def test_unmet_counts_are_visible_in_partial_markdown(self):
        _, project = self.create_project()
        self.seed(project)
        plain = {'role':'assistant','content':'자료가 부족합니다.'}
        generated = {'role':'assistant','content':json.dumps(document())}
        with patch('backend.agent.runtime.complete',side_effect=[plain,plain,generated]), \
             patch('backend.agent.runtime.run_tool') as tool:
            result = self.chat(project,intent='draft',constraints={'minimum_counts':{'statistics':2}})[1]
        tool.assert_not_called()
        self.assertEqual(result['status'],'limit_reached')
        self.assertFalse(result['draft']['constraints_passed'])
        self.assertIn('자료 조건 미충족',result['draft']['markdown'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
