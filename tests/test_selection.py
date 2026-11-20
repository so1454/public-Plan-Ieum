"""선택 확정·오래된 후보 거부·재생성·WBS 연결을 분리 DB로 검사한다."""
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
from backend.db import connect


class SelectionTests(unittest.TestCase):
    setUp = support.ProjectTests.setUp
    tearDown = support.ProjectTests.tearDown
    call = support.ProjectTests.call
    create_project = support.ProjectTests.create
    chat = memory_support.MemoryTests.chat
    seed = memory_support.MemoryTests.seed

    def prepared(self):
        _, project = self.create_project()
        self.seed(project)
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(document())}):
            result = self.chat(project,intent='draft')[1]
        return project, result['run_id']

    def choose(self, project, draft_run_id, idea='I02', **changes):
        body = {'session_id':project['session_id'],'draft_run_id':draft_run_id,
                'selected_idea_id':idea,'reason':'사용자가 우선 조사할 방향으로 선택했습니다.',**changes}
        return self.call('POST','/projects/'+project['project_id']+'/idea-selection',body)

    def schedule(self, project):
        return self.chat(project,intent='schedule',schedule={'available_slots':SLOTS,'tasks':[task()]})[1]

    def test_choice_persists_without_model_tool_or_plan_and_logs_complete(self):
        project, version = self.prepared()
        with patch('backend.agent.runtime.complete') as model,patch('backend.agent.runtime.run_tool') as tool:
            status,result = self.choose(project,version)
        self.assertEqual(status,200)
        model.assert_not_called();tool.assert_not_called()
        self.assertTrue(result['draft']['idea_selection_confirmed'])
        self.assertFalse(result['draft']['user_confirmed'])
        self.assertTrue(result['draft']['selection_requires_regeneration'])
        self.assertEqual(self.call('GET','/plans')[1],[])
        snapshot = self.call('GET','/projects/'+project['project_id']+'/workspace')[1]
        self.assertEqual(snapshot['draft']['selection']['selected_idea_id'],'I02')
        self.assertTrue(snapshot['draft_review_required'])
        detail = self.call('GET','/logs/'+result['run_id'])[1]
        self.assertTrue(detail['complete'])
        self.assertEqual(detail['status'],'completed')
        self.assertTrue(any(event['event_type']=='IDEA_SELECTED' for event in detail['events']))

    def test_different_choice_blocks_schedule_before_model(self):
        project, version = self.prepared()
        self.choose(project,version)
        with patch('backend.agent.runtime.complete') as model:
            result = self.schedule(project)
        self.assertEqual(result['errors'][-1]['code'],'WBS_SELECTION_NEEDS_DRAFT')
        self.assertIsNone(result['schedule']);model.assert_not_called()

    def test_regeneration_locks_candidates_choice_reason_then_saves_and_exports(self):
        project, version = self.prepared()
        self.choose(project,version)
        generated = document()
        for key in ('ideas','selected_idea_id','selection_reason'):
            generated.pop(key)
        generated['overview'] = '선택한 두 번째 안의 새 개요입니다.'
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(generated)}) as model, \
             patch('backend.agent.runtime.run_tool') as tool:
            result = self.chat(project,intent='draft')[1]
        self.assertEqual(result['status'],'completed')
        self.assertEqual(model.call_count,1);tool.assert_not_called()
        self.assertEqual(result['draft']['document']['selected_idea_id'],'I02')
        self.assertEqual(result['draft']['document']['ideas'],document()['ideas'])
        self.assertFalse(result['draft']['selection_requires_regeneration'])
        self.assertTrue(result['draft']['idea_selection_confirmed'])
        self.assertEqual(result['draft']['selection']['origin_draft_run_id'],version)
        self.assertIn('fixed_fields',model.call_args.args[0][-1]['content'])
        ready = self.schedule(project)
        self.assertEqual(ready['schedule']['status'],'ready')
        plan = self.call('POST','/plans',ready['schedule']['plan_payload'])[1]['plan']
        self.assertEqual(plan['document']['idea_selection']['selected_idea_id'],'I02')
        status,_,body = asyncio.run(raw('/plans/'+plan['plan_id']+'/export/markdown'))
        self.assertEqual(status,200)
        self.assertIn('사용자 선택 확정: I02',body.decode())
        self.assertEqual(self.choose(project,version)[0],409)

    def test_model_cannot_silently_change_choice_or_candidates(self):
        project, version = self.prepared()
        self.choose(project,version)
        before = deepcopy(memory.load(project['project_id'],project['session_id'])[0]['latest_draft'])
        for changed in ('selection','candidates'):
            generated = document()
            generated['selected_idea_id']='I02'
            generated['selection_reason']=before['selection']['reason']
            if changed=='selection':
                generated['selected_idea_id']='I03'
            else:
                generated['ideas'][1]['title']='이미 선택한 후보를 다른 내용으로 바꿈'
            with self.subTest(changed=changed),patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(generated)}):
                result = self.chat(project,intent='draft')[1]
            self.assertEqual(result['errors'][-1]['code'],'DRAFT_SELECTION_CONFLICT')
            self.assertIsNone(result['draft'])
            self.assertEqual(memory.load(project['project_id'],project['session_id'])[0]['latest_draft'],before)

    def test_same_choice_keeps_draft_but_does_not_approve_document(self):
        project, version = self.prepared()
        result = self.choose(project,version,'I01')[1]
        self.assertFalse(result['draft']['selection_requires_regeneration'])
        self.assertFalse(result['draft']['user_confirmed'])
        self.assertEqual(self.schedule(project)['schedule']['status'],'ready')

    def test_stale_version_other_project_session_and_no_draft_are_rejected(self):
        project, version = self.prepared()
        _, other = self.create_project()
        for owner, run_id, extra in [(project,'stale',{}),(other,version,{}),
                                      (project,version,{'session_id':other['session_id']})]:
            with self.subTest(owner=owner['project_id'],run_id=run_id,extra=extra):
                self.assertEqual(self.choose(owner,run_id,**extra)[0],409)
        self.assertEqual(self.call('POST','/projects/missing/idea-selection',{
            'session_id':'s','draft_run_id':'r','selected_idea_id':'I01','reason':'선택'})[0],404)
        self.assertEqual(self.choose(project,version,'I99')[0],422)
        self.assertEqual(self.choose(project,version,reason=' ')[0],422)

    def test_secret_link_and_missing_source_do_not_replace_selection_or_echo(self):
        project, version = self.prepared()
        before = memory.load(project['project_id'],project['session_id'])[1]
        for reason in ('https://invented.invalid','PRIVATE_CHOICE_KEY'):
            with self.subTest(reason=reason),patch.dict('os.environ',{'GMS_API_KEY':'PRIVATE_CHOICE_KEY'}):
                status,result = self.choose(project,version,reason=reason)
            self.assertEqual(status,409)
            self.assertNotIn(reason,json.dumps(result))
            self.assertEqual(memory.load(project['project_id'],project['session_id'])[1],before)
        data = json.loads(before);data['sources']=[]
        with connect() as connection:
            connection.execute('UPDATE projects SET memory_json=? WHERE project_id=?',(json.dumps(data),project['project_id']))
        self.assertEqual(self.choose(project,version)[0],409)

    def test_concurrent_memory_write_rejects_selection_and_preserves_other_update(self):
        project, version = self.prepared()
        real_commit = memory.commit
        def collision(project_id,session_id,token,data,timestamp):
            current = json.loads(token);current['concurrent_marker']='preserved'
            with connect() as connection:
                connection.execute('UPDATE projects SET memory_json=? WHERE project_id=?',(json.dumps(current),project_id))
            real_commit(project_id,session_id,token,data,timestamp)
        with patch('backend.selection.memory.commit',side_effect=collision):
            self.assertEqual(self.choose(project,version)[0],409)
        current = memory.load(project['project_id'],project['session_id'])[0]
        self.assertEqual(current['concurrent_marker'],'preserved')
        self.assertIsNone(current['latest_draft']['selection'])

    def test_choice_survives_normal_chat_and_failed_model(self):
        project, version = self.prepared()
        self.choose(project,version)
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':'선택한 방향을 기억합니다.'}) as model:
            self.chat(project,'선택한 방향을 기억해줘')
        self.assertIn('I02',str(model.call_args.args[0]))
        before = deepcopy(memory.load(project['project_id'],project['session_id'])[0]['latest_draft'])
        with patch('backend.agent.runtime.complete',side_effect=ModelError('GMS_TIMEOUT','모델 응답 지연')):
            result = self.chat(project,intent='draft')[1]
        self.assertFalse(result['memory']['saved'])
        self.assertEqual(memory.load(project['project_id'],project['session_id'])[0]['latest_draft'],before)

    def test_logging_subscriber_failure_does_not_cancel_user_choice(self):
        project, version = self.prepared()
        with patch('backend.agent.logging_agent.LoggingAgent.consume',side_effect=RuntimeError('test failure')):
            status,result = self.choose(project,version)
        self.assertEqual(status,200)
        self.assertTrue(result['memory_saved'])
        self.assertEqual(result['logging']['status'],'unavailable')
        self.assertEqual(memory.load(project['project_id'],project['session_id'])[0]['latest_draft']['selection']['selected_idea_id'],'I02')
