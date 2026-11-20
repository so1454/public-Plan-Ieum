"""실제 이벤트 구독·SQLite·ASGI 로그 API. 모델은 대역이며 외부 호출은 없다."""
import json
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_projects as support
from backend.agent.events import EventBus, EventStream
from backend.agent.logging_agent import LoggingAgent
from backend.agent.llm import ModelError
from backend.agent.memory import load
from backend.db import init_db

DONE = {'role':'assistant','content':'안녕하세요.'}
STAT = {'org_id':'101','table_id':'T1','title':'청년 고용률','source_url':'https://kosis.kr/t1'}
OK = {'ok':True,'data':[STAT],'error':None,'meta':{'elapsed_ms':12}}
CALL = {'role':'assistant','content':None,'tool_calls':[{'id':'c1','type':'function',
        'function':{'name':'search_statistics','arguments':json.dumps({'query':'청년 고용','limit':1})}}]}


class LogTests(unittest.TestCase):
    setUp = support.ProjectTests.setUp
    tearDown = support.ProjectTests.tearDown
    call = support.ProjectTests.call
    create_project = support.ProjectTests.create

    def chat(self, project, **extra):
        return self.call('POST','/chat',{'project_id':project['project_id'],'message':'안녕',**extra})[1]

    @patch('backend.agent.runtime.complete',return_value=DONE)
    def test_saved_events_have_order_and_complete_run(self, model):
        _, project = self.create_project()
        result = self.chat(project)
        self.assertEqual(result['logging']['status'],'saved')
        self.assertEqual(result['logging']['published_events'],result['logging']['saved_events'])
        status, detail = self.call('GET','/logs/'+result['run_id'])
        self.assertEqual(status,200)
        self.assertTrue(detail['complete'])
        self.assertEqual(detail['status'],'completed')
        self.assertEqual(detail['events'][0]['event_type'],'REQUEST_RECEIVED')
        self.assertEqual(detail['events'][-1]['event_type'],'RUN_FINISHED')
        self.assertEqual([event['seq'] for event in detail['events']],list(range(1,detail['event_count']+1)))
        self.assertTrue(all(event['session_id']==project['session_id'] for event in detail['events']))
        self.assertTrue(all(event['timestamp'].endswith('+09:00') for event in detail['events']))
        self.assertEqual(model.call_count,1)  # Logging Agent는 모델 호출 없음
        init_db()
        self.assertEqual(self.call('GET','/logs/'+result['run_id'])[1],detail)

    @patch('backend.agent.runtime.complete',side_effect=ModelError('GMS_TIMEOUT','모델 응답 지연'))
    def test_failed_model_is_diagnosable(self, model):
        _, project = self.create_project()
        result = self.chat(project)
        detail = self.call('GET','/logs/'+result['run_id'])[1]
        self.assertEqual(detail['status'],'failed')
        self.assertTrue(detail['complete'])
        self.assertTrue(any(item['stage']=='model' and item['error_code']=='GMS_TIMEOUT' for item in detail['problems']))
        self.assertFalse(result['memory']['saved'])

    @patch('backend.agent.logging_agent.LoggingAgent.consume',side_effect=sqlite3.OperationalError('PRIVATE ERROR'))
    @patch('backend.agent.runtime.complete',return_value=DONE)
    def test_logger_failure_keeps_main_and_memory_running(self, model, consume):
        _, project = self.create_project()
        result = self.chat(project)
        self.assertEqual(result['status'],'completed')
        self.assertTrue(result['memory']['saved'])
        self.assertEqual(result['logging']['status'],'unavailable')
        self.assertEqual(result['logging']['error_code'],'LOG_SAVE_FAILED')
        self.assertEqual(consume.call_count,1)
        self.assertNotIn('PRIVATE ERROR',json.dumps(result))
        self.assertEqual(self.call('GET','/logs')[1],[])

    @patch('backend.main.create_event_bus',side_effect=EventBus)
    @patch('backend.agent.runtime.complete',return_value=DONE)
    def test_missing_subscriber_keeps_main_running(self, model, create_bus):
        _, project = self.create_project()
        result = self.chat(project)
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['logging']['error_code'],'LOG_SUBSCRIBER_MISSING')
        self.assertTrue(result['trace'])
        self.assertTrue(result['memory']['saved'])

    @patch('backend.agent.runtime.complete',return_value=DONE)
    def test_partial_log_is_marked_incomplete_and_failure_is_not_retried(self, model):
        _, project = self.create_project()
        bus, agent = EventBus(), LoggingAgent()
        count = 0
        def consume(event):
            nonlocal count
            count += 1
            if count > 3:
                raise OSError('disk failure')
            return agent.consume(event)
        bus.subscribe(consume)
        with patch('backend.main.create_event_bus',return_value=bus):
            result = self.chat(project)
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['logging']['status'],'partial')
        self.assertEqual(count,4)
        detail = self.call('GET','/logs/'+result['run_id'])[1]
        self.assertEqual(detail['event_count'],3)
        self.assertFalse(detail['complete'])
        self.assertEqual(detail['status'],'running')

    @patch('backend.agent.runtime.complete',return_value=DONE)
    def test_project_session_filters_and_pagination(self, model):
        _, first = self.create_project()
        _, second = self.create_project()
        first_run = self.chat(first)['run_id']
        second_run = self.chat(second)['run_id']
        self.assertEqual([row['run_id'] for row in self.call('GET','/logs?project_id='+first['project_id'])[1]],[first_run])
        self.assertEqual([row['run_id'] for row in self.call('GET','/logs?session_id='+second['session_id'])[1]],[second_run])
        self.assertEqual(self.call('GET','/logs?project_id='+first['project_id']+'&session_id='+second['session_id'])[1],[])
        self.assertEqual(len(self.call('GET','/logs?limit=1&offset=1')[1]),1)
        self.assertEqual(self.call('GET','/logs?limit=101')[0],422)
        self.assertEqual(self.call('GET','/logs?offset=-1')[0],422)

    @patch('backend.agent.runtime.complete',return_value=DONE)
    def test_delete_only_log_and_no_patch_route(self, model):
        _, project = self.create_project()
        result = self.chat(project)
        before = load(project['project_id'],project['session_id'])[1]
        _, plan = self.call('POST','/plans',{'project_id':project['project_id'],'title':'실습 계획',
            'start_at':'2026-11-19T11:00:00+09:00','end_at':'2026-11-19T12:00:00+09:00',
            'document':{},'sources':[],'wbs':[{'task_id':'W1','task_name':'조사','estimated_minutes':60,
                'start_at':'2026-11-19T11:00:00+09:00','end_at':'2026-11-19T12:00:00+09:00'}]})
        self.assertEqual(self.call('PATCH','/logs/'+result['run_id'],{})[0],405)
        self.assertEqual(self.call('DELETE','/logs/'+result['run_id']),(204,None))
        self.assertEqual(self.call('GET','/logs/'+result['run_id'])[0],404)
        self.assertEqual(self.call('DELETE','/logs/'+result['run_id'])[0],404)
        self.assertEqual(self.call('GET','/plans/'+plan['plan']['plan_id'])[0],200)
        self.assertEqual(load(project['project_id'],project['session_id'])[1],before)
        self.assertEqual(self.call('GET','/logs')[1],[])

    def test_redaction_and_duplicate_event_delivery(self):
        _, project = self.create_project()
        bus, agent = EventBus(), LoggingAgent()
        bus.subscribe(agent.consume)
        captured = []
        bus.subscribe(lambda event:captured.append(event))
        stream = EventStream(bus,project,'test-secret-run')
        with patch.dict('os.environ',{'GMS_API_KEY':'SECRET_TEST_KEY'}):
            stream.emit('REQUEST_RECEIVED','request',input_summary={'api_key':'hidden',
                'query':'SECRET_TEST_KEY token=privatevalue'})
        agent.consume(captured[0])
        detail = self.call('GET','/logs/test-secret-run')[1]
        self.assertEqual(detail['event_count'],1)
        text = json.dumps(detail)
        self.assertNotIn('SECRET_TEST_KEY',text)
        self.assertNotIn('privatevalue',text)
        self.assertNotIn('hidden',text)
        self.assertIn('REDACTED',text)
        collision = {**captured[0],'event_id':'different-event-id'}
        with self.assertRaises(sqlite3.IntegrityError):
            agent.consume(collision)

    @patch('backend.agent.runtime.run_tool',return_value=OK)
    @patch('backend.agent.runtime.complete')
    def test_replans_and_unmet_conditions_are_saved(self, model, tool):
        _, project = self.create_project()
        model.side_effect=[CALL,DONE,CALL,DONE,CALL,DONE,DONE]
        result = self.chat(project,constraints={'minimum_counts':{'statistics':2}})
        self.assertEqual(result['replan_count'],2)
        self.assertEqual(result['status'],'limit_reached')
        detail = self.call('GET','/logs/'+result['run_id'])[1]
        types = [event['event_type'] for event in detail['events']]
        self.assertEqual(types.count('REPLAN_STARTED'),2)
        self.assertEqual(types.count('REPLAN_FINISHED'),2)
        self.assertTrue(any(item['event_type']=='CONSTRAINT_CHECKED' for item in detail['problems']))
        self.assertEqual(tool.call_count,1)

    @patch('backend.agent.runtime.run_tool')
    @patch('backend.agent.runtime.complete')
    def test_retry_event_and_tool_timing(self, model, tool):
        _, project = self.create_project()
        model.side_effect=[CALL,DONE]
        tool.side_effect=[{'ok':False,'data':None,'error':{'code':'TIMEOUT','safe_message':'지연','retryable':True},'meta':{}},OK]
        result = self.chat(project,constraints={'minimum_counts':{'statistics':1}})
        events = self.call('GET','/logs/'+result['run_id'])[1]['events']
        self.assertTrue(any(event['event_type']=='TOOL_RETRIED' and event['error_code']=='TIMEOUT' for event in events))
        completed = next(event for event in events if event['event_type']=='TOOL_COMPLETED')
        self.assertEqual(completed['elapsed_ms'],12)
        self.assertEqual(completed['output_summary']['result_count'],1)

    @patch('backend.agent.runtime.run_tool',return_value={'ok':False,'data':None,'error':{'code':'AUTH_ERROR','safe_message':'인증 필요','retryable':False},'meta':{}})
    @patch('backend.agent.runtime.complete')
    def test_tool_failure_is_distinguished_from_model_failure(self, model, tool):
        _, project = self.create_project()
        model.side_effect=[CALL,DONE,DONE]
        result = self.chat(project,constraints={'minimum_counts':{'statistics':1}})
        detail = self.call('GET','/logs/'+result['run_id'])[1]
        self.assertTrue(any(item['stage']=='tool' and item['error_code']=='AUTH_ERROR' for item in detail['problems']))
        self.assertEqual(result['logging']['status'],'saved')


if __name__ == '__main__':
    unittest.main(verbosity=2)
