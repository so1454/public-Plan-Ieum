"""API 발췌와 제안 구분·출처 조작 방지·옛 초안 호환·저장/내보내기 연결 검사."""
import asyncio
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

import test_projects as support
import test_memory as memory_support
from test_draft import document, SOURCE
from test_schedule import SLOTS, task
from test_web import raw
from backend.agent import memory
from backend.agent.draft import build, build_selected, DraftError

SERVICE={'source_id':'public_services:S1','kind':'public_services','service_id':'S1',
    'title':'검증용 직무 전환 교육 안내','agency':'검증용 기관','target':'API에 기재된 교육 대상',
    'support_content':'API에 기재된 상담 및 교육 안내','updated_at':'2026-11-19',
    'source_url':'https://example.org/services/S1'}


def proposed(services=None):
    value=document()
    value['analysis']['service_comparisons']=[{'source_id':source['source_id'],
        'strength_hypothesis':'교육 정보 탐색에 도움이 될 가능성을 검토합니다.',
        'improvement_proposal':'조회 결과의 출처를 함께 비교하는 방안을 제안합니다.',
        'verification_question':'실제 이용 과정에서 어떤 정보가 부족한지 확인해야 합니다.'} for source in services or []]
    return value


class ComparisonTests(unittest.TestCase):
    setUp=support.ProjectTests.setUp
    tearDown=support.ProjectTests.tearDown
    call=support.ProjectTests.call
    create_project=support.ProjectTests.create
    chat=memory_support.MemoryTests.chat
    seed=memory_support.MemoryTests.seed

    def test_api_fields_are_copied_by_code_and_proposals_labeled(self):
        result=build_selected(json.dumps(proposed([SERVICE])),[SOURCE,SERVICE],None)
        report=result['document']['analysis']
        self.assertEqual(report['service_facts'][0]['api_fields']['target'],SERVICE['target'])
        self.assertEqual(report['service_status'],'available')
        self.assertTrue(report['semantic_review_required'])
        self.assertIn('장점 해석 — 가설',result['markdown'])
        self.assertIn('AS-IS — 가설',result['markdown'])
        self.assertIn('확인 방법',result['markdown'])
        self.assertIn(SERVICE['source_id'],result['source_ids'])

    def test_unknown_wrong_kind_duplicate_or_missing_comparison_rejected(self):
        for ids in [['invented:X'],[SOURCE['source_id']],[SERVICE['source_id']]*2,[]]:
            value=proposed([SERVICE])
            row=value['analysis']['service_comparisons'][0]
            value['analysis']['service_comparisons']=[{**row,'source_id':identifier} for identifier in ids]
            with self.subTest(ids=ids),self.assertRaises(DraftError):
                build_selected(json.dumps(value),[SOURCE,SERVICE],None)

    def test_unknown_transition_source_rejected(self):
        value=proposed([SERVICE]);value['analysis']['transitions'][0]['source_ids']=['invented:X']
        with self.assertRaises(DraftError) as error:
            build_selected(json.dumps(value),[SOURCE,SERVICE],None)
        self.assertEqual(error.exception.code,'DRAFT_COMPARISON_ERROR')

    def test_model_fact_injection_and_forged_saved_snapshot_rejected(self):
        value=proposed([SERVICE]);value['analysis']['service_facts']=[{'target':'유효 자격을 확인했다고 주장'}]
        with self.assertRaises(DraftError):
            build_selected(json.dumps(value),[SOURCE,SERVICE],None)
        good=build_selected(json.dumps(proposed([SERVICE])),[SOURCE,SERVICE],None)['document']
        good['analysis']['service_facts'][0]['api_fields']['target']='API에 없는 대상'
        with self.assertRaises(DraftError):
            build(json.dumps(good),[SOURCE,SERVICE])

    def test_no_public_service_never_becomes_a_fake_service_comparison(self):
        result=build_selected(json.dumps(proposed()),[SOURCE],None)
        self.assertEqual(result['comparison_status'],'no_public_services')
        self.assertEqual(result['document']['analysis']['service_facts'],[])
        self.assertIn('서비스 비교를 수행하지 않았습니다',result['markdown'])
        self.assertIn('확인된 현황이 아닌 조사할 가설',result['markdown'])

    def test_old_drafts_read_but_new_generation_requires_analysis(self):
        legacy=document();legacy.pop('analysis')
        self.assertEqual(build(json.dumps(legacy),[SOURCE])['comparison_status'],'not_generated')
        with self.assertRaises(DraftError):
            build_selected(json.dumps(legacy),[SOURCE],None)

    def test_long_fields_missing_values_and_links_are_explicit_excerpts(self):
        source=deepcopy(SERVICE);source['agency']=None
        source['support_content']='상담 | 안내\nhttps://example.org/detail '+('가'*900)
        result=build_selected(json.dumps(proposed([source])),[SOURCE,source],None)
        fact=result['document']['analysis']['service_facts'][0]
        self.assertIsNone(fact['api_fields']['agency'])
        self.assertLessEqual(len(fact['api_fields']['support_content']),800)
        self.assertIn('support_content',fact['abbreviated_fields'])
        self.assertIn('미제공',result['markdown'])
        self.assertIn('상담 \\| 안내',result['markdown'])
        self.assertNotIn('https://example.org/detail',result['markdown'])
        self.assertIn('\n|---|---|---|---|---|\n|',result['markdown'])

    def test_new_services_do_not_invalidate_old_snapshot_but_changed_api_fields_do(self):
        good=build_selected(json.dumps(proposed([SERVICE])),[SOURCE,SERVICE],None)['document']
        added={**SERVICE,'source_id':'public_services:A0','service_id':'A0'}
        self.assertEqual(build(json.dumps(good),[SOURCE,SERVICE,added])['comparison_status'],'available')
        with self.assertRaises(DraftError):
            build(json.dumps(good),[SOURCE,{**SERVICE,'support_content':'새로 바뀐 지원내용'}])

    def test_model_analysis_secret_rejected(self):
        value=proposed([SERVICE]);value['analysis']['service_comparisons'][0]['improvement_proposal']='PRIVATE_COMPARISON_KEY'
        with patch.dict('os.environ',{'GMS_API_KEY':'PRIVATE_COMPARISON_KEY'}),self.assertRaises(DraftError) as error:
            build_selected(json.dumps(value),[SOURCE,SERVICE],None)
        self.assertEqual(error.exception.code,'DRAFT_SECRET')

    def test_api_memory_schedule_save_export_and_failed_new_generation(self):
        _,project=self.create_project();self.seed(project)
        previous,token=memory.load(project['project_id'],project['session_id'])
        previous['sources'].append(deepcopy(SERVICE))
        memory.commit(project['project_id'],project['session_id'],token,previous,'2026-11-19T11:00:00+09:00')
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(proposed([SERVICE]))}) as model, \
             patch('backend.agent.runtime.run_tool') as tool:
            result=self.chat(project,intent='draft')[1]
        self.assertEqual(result['status'],'completed');self.assertEqual(model.call_count,1);tool.assert_not_called()
        self.assertEqual(model.call_args.kwargs['max_completion_tokens'],6144)
        self.assertEqual(result['execution_budget']['draft_response_token_limit'],6144)
        snapshot=self.call('GET','/projects/'+project['project_id']+'/workspace')[1]
        self.assertEqual(snapshot['draft']['comparison_status'],'available')
        ready=self.chat(project,intent='schedule',schedule={'available_slots':SLOTS,'tasks':[task(minutes=60)]})[1]
        plan=self.call('POST','/plans',ready['schedule']['plan_payload'])[1]['plan']
        status,_,body=asyncio.run(raw('/plans/'+plan['plan_id']+'/export/markdown'))
        self.assertEqual(status,200);self.assertIn('AS-IS / TO-BE',body.decode())
        before=deepcopy(memory.load(project['project_id'],project['session_id'])[0]['latest_draft'])
        bad=proposed([SERVICE]);bad['analysis']['transitions'][0]['source_ids']=['invented:X']
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(bad)}):
            failed=self.chat(project,intent='draft')[1]
        self.assertIsNone(failed['draft'])
        self.assertEqual(memory.load(project['project_id'],project['session_id'])[0]['latest_draft'],before)

    def test_changed_api_snapshot_can_regenerate_while_keeping_valid_idea_choice(self):
        _,project=self.create_project();self.seed(project)
        previous,token=memory.load(project['project_id'],project['session_id'])
        previous['sources'].append(deepcopy(SERVICE))
        memory.commit(project['project_id'],project['session_id'],token,previous,'2026-11-19T11:00:00+09:00')
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(proposed([SERVICE]))}):
            draft=self.chat(project,intent='draft')[1]
        self.call('POST','/projects/'+project['project_id']+'/idea-selection',{
            'session_id':project['session_id'],'draft_run_id':draft['run_id'],'selected_idea_id':'I01',
            'reason':document()['selection_reason']})
        previous,token=memory.load(project['project_id'],project['session_id'])
        service=next(source for source in previous['sources'] if source['source_id']==SERVICE['source_id'])
        service['support_content']='새 API 조회로 갱신된 교육 안내'
        memory.commit(project['project_id'],project['session_id'],token,previous,'2026-11-19T12:00:00+09:00')
        self.assertTrue(self.call('GET','/projects/'+project['project_id']+'/workspace')[1]['draft_review_required'])
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(proposed([SERVICE]))}):
            updated=self.chat(project,intent='draft')[1]
        self.assertTrue(updated['draft']['idea_selection_confirmed'])
        self.assertEqual(updated['draft']['document']['analysis']['service_facts'][0]['api_fields']['support_content'],service['support_content'])
