"""가설 생성·수정 선택·Memory·대상 변경 시 후속 문서 검토를 임시 DB로 검사한다."""
import asyncio
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

import test_projects as support
import test_memory as memory_support
from test_draft import document
from test_schedule import SLOTS, task
from test_web import raw
from backend.agent import memory
from backend.agent.llm import ModelError


def candidates():
    return {'candidates':[{'persona_id':f'P{i:02d}','label':label,
        'situation':'직무 전환을 준비하는 가상의 대상입니다.','goal':'필요한 공공정보를 찾습니다.',
        'pain_point':'자료를 따로 찾아야 한다는 가설입니다.','assumptions':['실제 정보 탐색 어려움은 사용자 조사로 확인해야 합니다.']}
        for i,label in enumerate(['전환 준비자','초기 구직자','지역 지원 담당자'],1)]}


class PersonaTests(unittest.TestCase):
    setUp=support.ProjectTests.setUp
    tearDown=support.ProjectTests.tearDown
    call=support.ProjectTests.call
    create_project=support.ProjectTests.create
    chat=memory_support.MemoryTests.chat
    seed=memory_support.MemoryTests.seed

    def generate(self,project,**extra):
        return self.call('POST','/projects/'+project['project_id']+'/personas',
            {'session_id':project['session_id'],**extra})

    def prepared(self):
        _,project=self.create_project()
        with patch('backend.agent.runtime.complete',return_value={'content':json.dumps(candidates())}):
            status,result=self.generate(project)
        self.assertEqual(status,200)
        return project,result['personas']['generation_id']

    def select(self,project,generation,persona='P02',**extra):
        return self.call('POST','/projects/'+project['project_id']+'/persona-selection',{
            'session_id':project['session_id'],'generation_id':generation,'selected_persona_id':persona,
            'reason':'이번 기획에서 우선 살펴볼 대상입니다.',**extra})

    def draft(self,project,value=None):
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(value or document())}):
            return self.chat(project,intent='draft')[1]

    def schedule(self,project):
        return self.chat(project,intent='schedule',schedule={'available_slots':SLOTS,'tasks':[task(minutes=60)]})[1]

    def test_generate_three_hypotheses_before_research_without_tool(self):
        _,project=self.create_project()
        with patch('backend.agent.runtime.complete',return_value={'content':json.dumps(candidates())}) as model, \
             patch('backend.agent.runtime.run_tool') as tool:
            status,result=self.generate(project)
        self.assertEqual(status,200);self.assertEqual(model.call_count,1);tool.assert_not_called()
        self.assertEqual(len(result['personas']['candidates']),3)
        self.assertEqual(result['personas']['kind'],'hypothesis')
        self.assertFalse(result['personas']['validated'])
        snapshot=self.call('GET','/projects/'+project['project_id']+'/workspace')[1]
        self.assertTrue(snapshot['persona_selection_required'])
        self.assertEqual(snapshot['sources'],[])
        log=self.call('GET','/logs/'+result['run_id'])[1]
        self.assertTrue(log['complete']);self.assertEqual(log['status'],'completed')

    def test_unselected_workflow_stops_before_model_including_condition_extraction(self):
        project,generation=self.prepared()
        with patch('backend.agent.runtime.complete') as model,patch('backend.agent.runtime.run_tool') as tool:
            result=self.chat(project,auto_conditions=True)[1]
        model.assert_not_called();tool.assert_not_called()
        self.assertEqual(result['errors'][-1]['code'],'PERSONA_SELECTION_REQUIRED')
        self.assertTrue(result['memory']['saved'])
        self.assertEqual(memory.load(project['project_id'],project['session_id'])[0]['personas']['generation_id'],generation)

    def test_select_edit_without_model_and_context_survives_chat(self):
        project,generation=self.prepared()
        with patch('backend.agent.runtime.complete') as model:
            status,result=self.select(project,generation,edits={'label':'지역 직무전환 준비자','goal':'지역 교육 지원을 조사합니다.'})
        self.assertEqual(status,200);model.assert_not_called()
        selected=result['personas']['selection']
        self.assertEqual(selected['persona']['label'],'지역 직무전환 준비자')
        self.assertFalse(selected['validated'])
        self.assertEqual(result['personas']['candidates'][1]['label'],'초기 구직자')
        with patch('backend.agent.runtime.complete',return_value=memory_support.DONE) as model:
            self.chat(project,'선택한 대상을 기억해줘')
        self.assertIn('지역 직무전환 준비자',str(model.call_args.args[0]))
        self.assertEqual(memory.load(project['project_id'],project['session_id'])[0]['personas']['selection'],selected)

    def test_bad_candidates_tool_request_and_secret_do_not_replace_memory(self):
        project,generation=self.prepared()
        self.select(project,generation)
        before=memory.load(project['project_id'],project['session_id'])[1]
        duplicated=candidates();duplicated['candidates'][2]['persona_id']='P01'
        unsafe=candidates();unsafe['candidates'][0]['label']='PRIVATE_PERSONA_KEY'
        for reply in [{'content':'not-json'},{'content':json.dumps(duplicated)},
                      {'content':json.dumps(unsafe)},{'content':'{}','tool_calls':[{'id':'unexpected'}]}]:
            with self.subTest(reply=reply),patch.dict('os.environ',{'GMS_API_KEY':'PRIVATE_PERSONA_KEY'}), \
                 patch('backend.agent.runtime.complete',return_value=reply):
                status,result=self.generate(project,expected_generation_id=generation)
            self.assertEqual(status,409)
            self.assertNotIn('PRIVATE_PERSONA_KEY',json.dumps(result))
            self.assertEqual(memory.load(project['project_id'],project['session_id'])[1],before)

    def test_model_failure_preserves_selection_and_failure_log(self):
        project,generation=self.prepared();self.select(project,generation)
        before=memory.load(project['project_id'],project['session_id'])[1]
        with patch('backend.agent.runtime.complete',side_effect=ModelError('GMS_TIMEOUT','모델 응답 지연')):
            self.assertEqual(self.generate(project,expected_generation_id=generation)[0],502)
        self.assertEqual(memory.load(project['project_id'],project['session_id'])[1],before)
        runs=self.call('GET','/logs?project_id='+project['project_id'])[1]
        failed=[item for item in runs if item['status']=='failed']
        self.assertTrue(failed)
        self.assertTrue(self.call('GET','/logs/'+failed[0]['run_id'])[1]['complete'])

    def test_version_session_and_invalid_edit_rejections(self):
        project,generation=self.prepared();_,other=self.create_project()
        with patch('backend.agent.runtime.complete') as model:
            self.assertEqual(self.generate(project)[0],409)
            self.assertEqual(self.generate(project,session_id=other['session_id'])[0],409)
            model.assert_not_called()
        self.assertEqual(self.select(project,'old')[0],409)
        self.assertEqual(self.select(other,generation)[0],409)
        self.assertEqual(self.select(project,generation,'P99')[0],422)
        self.assertEqual(self.select(project,generation,edits={'goal':None})[0],422)
        self.assertEqual(self.select(project,generation,edits={'validated':True})[0],422)
        self.assertEqual(self.select(project,generation,edits={'goal':' '})[0],422)
        self.assertEqual(self.select(project,generation,edits={'assumptions':['']})[0],409)

    def test_selected_persona_in_draft_saved_plan_and_markdown(self):
        project,generation=self.prepared();self.select(project,generation)
        self.seed(project)
        draft=self.draft(project)
        self.assertEqual(draft['draft']['document']['persona']['persona']['persona_id'],'P02')
        self.assertIn('선택한 페르소나',draft['draft']['markdown'])
        ready=self.schedule(project)
        self.assertEqual(ready['schedule']['status'],'ready')
        status,saved=self.call('POST','/plans',ready['schedule']['plan_payload'])
        self.assertEqual(status,201)
        self.assertEqual(saved['plan']['document']['persona'],draft['draft']['document']['persona'])
        status,_,body=asyncio.run(raw('/plans/'+saved['plan']['plan_id']+'/export/markdown'))
        self.assertEqual(status,200);self.assertIn('조사 전 가설',body.decode())

    def test_persona_change_invalidates_old_draft_and_idea_choice_but_keeps_saved_plan(self):
        project,generation=self.prepared();self.select(project,generation)
        self.seed(project);draft=self.draft(project)
        _,choice=self.call('POST','/projects/'+project['project_id']+'/idea-selection',{
            'session_id':project['session_id'],'draft_run_id':draft['run_id'],
            'selected_idea_id':'I01','reason':'선택한 대상에게 맞는 방향으로 가정합니다.'})
        plan=self.call('POST','/plans',self.schedule(project)['schedule']['plan_payload'])[1]['plan']
        self.select(project,generation,edits={'goal':'새로운 목표를 조사합니다.'})
        snapshot=self.call('GET','/projects/'+project['project_id']+'/workspace')[1]
        self.assertTrue(snapshot['draft']['persona_review_required'])
        with patch('backend.agent.runtime.complete') as model:
            self.assertEqual(self.schedule(project)['errors'][-1]['code'],'WBS_PERSONA_NEEDS_DRAFT')
            model.assert_not_called()
        self.assertEqual(self.call('POST','/projects/'+project['project_id']+'/idea-selection',{
            'session_id':project['session_id'],'draft_run_id':draft['run_id'],'selected_idea_id':'I01','reason':'선택'})[0],409)
        new=self.draft(project)
        self.assertFalse(new['draft']['idea_selection_confirmed'])
        self.assertEqual(new['draft']['document']['persona']['persona']['goal'],'새로운 목표를 조사합니다.')
        self.assertEqual(self.call('GET','/plans/'+plan['plan_id'])[1],plan)

    def test_model_cannot_replace_fixed_persona(self):
        project,generation=self.prepared();self.select(project,generation);self.seed(project)
        good=self.draft(project)
        before=deepcopy(memory.load(project['project_id'],project['session_id'])[0]['latest_draft'])
        changed=deepcopy(good['draft']['document'])
        changed['persona']['persona']['label']='모델이 바꾼 대상'
        result=self.draft(project,changed)
        self.assertIsNone(result['draft'])
        self.assertEqual(memory.load(project['project_id'],project['session_id'])[0]['latest_draft'],before)

    def test_explicit_regeneration_requires_reselection_and_old_version_is_rejected(self):
        project,generation=self.prepared();self.select(project,generation)
        with patch('backend.agent.runtime.complete',return_value={'content':json.dumps(candidates())}):
            status,result=self.generate(project,expected_generation_id=generation)
        self.assertEqual(status,200);self.assertIsNone(result['personas']['selection'])
        self.assertEqual(self.select(project,generation)[0],409)
        self.assertEqual(self.select(project,result['personas']['generation_id'])[0],200)

    def test_concurrent_update_blocks_generated_candidates(self):
        project,generation=self.prepared()
        real_commit=memory.commit
        def concurrent(project_id,session_id,token,data,timestamp):
            current=json.loads(token);current['marker']='newer'
            real_commit(project_id,session_id,token,current,timestamp)
            return real_commit(project_id,session_id,token,data,timestamp)
        with patch('backend.agent.runtime.complete',return_value={'content':json.dumps(candidates())}), \
             patch('backend.personas.memory.commit',side_effect=concurrent):
            self.assertEqual(self.generate(project,expected_generation_id=generation)[0],409)
        current=memory.load(project['project_id'],project['session_id'])[0]
        self.assertEqual(current['marker'],'newer')
        self.assertEqual(current['personas']['generation_id'],generation)

    def test_unsafe_user_edits_do_not_echo_or_replace_selection(self):
        project,generation=self.prepared();self.select(project,generation)
        before=memory.load(project['project_id'],project['session_id'])[1]
        for value in ('https://invented.invalid','PRIVATE_PERSONA_EDIT'):
            with self.subTest(value=value),patch.dict('os.environ',{'GMS_API_KEY':'PRIVATE_PERSONA_EDIT'}):
                status,result=self.select(project,generation,edits={'goal':value})
            self.assertEqual(status,409)
            self.assertNotIn(value,json.dumps(result))
            self.assertEqual(memory.load(project['project_id'],project['session_id'])[1],before)

    def test_logging_failure_keeps_persona_selection(self):
        project,generation=self.prepared()
        with patch('backend.agent.logging_agent.LoggingAgent.consume',side_effect=RuntimeError('test only')):
            status,result=self.select(project,generation)
        self.assertEqual(status,200)
        self.assertEqual(result['logging']['status'],'unavailable')
        self.assertIsNotNone(memory.load(project['project_id'],project['session_id'])[0]['personas']['selection'])
