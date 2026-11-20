"""실제 /chat과 임시 SQLite로 Memory의 지속·격리·재검사·경쟁 갱신을 검증한다."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_projects as support
from backend.agent import memory
from backend.agent.llm import ModelError
from backend.db import connect, init_db

STAT = {'org_id':'101','table_id':'T1','title':'청년 고용률','period_end':'2026',
        'source_url':'https://kosis.kr/t1'}
QUERY = {'role':'assistant','content':None,'tool_calls':[{'id':'c1','type':'function',
         'function':{'name':'search_statistics','arguments':json.dumps({'query':'청년 고용','limit':1})}}]}
DONE = {'role':'assistant','content':'확보한 자료를 참고했습니다.'}
OK = {'ok':True,'data':[STAT],'error':None,'meta':{'retrieved_at':'2026-11-19T11:00:00+09:00'}}


class MemoryTests(unittest.TestCase):
    setUp = support.ProjectTests.setUp
    tearDown = support.ProjectTests.tearDown
    call = support.ProjectTests.call
    create_project = support.ProjectTests.create

    def chat(self, project, message='통계 1개', **extra):
        return self.call('POST','/chat',{'project_id':project['project_id'],'message':message,**extra})

    def seed(self, project):
        with patch('backend.agent.runtime.complete', side_effect=[QUERY,DONE]), \
             patch('backend.agent.runtime.run_tool', return_value=OK):
            status, result = self.chat(project, constraints={'minimum_counts':{'statistics':1}})
        self.assertEqual(status,200)
        return result

    def test_followup_loads_history_sources_conditions_without_new_tool(self):
        _, project = self.create_project()
        first = self.seed(project)
        self.assertTrue(first['memory']['saved'])
        with patch('backend.agent.runtime.complete',return_value=DONE) as model, \
             patch('backend.agent.runtime.run_tool') as tool:
            status, second = self.chat(project,'그 자료로 기획 방향을 제안해줘')
        self.assertEqual(status,200)
        self.assertEqual(second['memory']['loaded_turns'],1)
        self.assertEqual(second['checks']['valid_counts']['statistics'],1)
        self.assertEqual(second['constraints']['minimum_counts']['statistics'],1)
        self.assertEqual(second['sources'][0]['retrieved_at'],OK['meta']['retrieved_at'])
        self.assertEqual(second['tool_results'],[])
        tool.assert_not_called()
        sent = model.call_args.args[0]
        self.assertTrue(any(item['role']=='user' and item['content']=='통계 1개' for item in sent))
        self.assertTrue(any('https://kosis.kr/t1' in str(item['content']) for item in sent))

    def test_project_and_session_isolation(self):
        _, first = self.create_project()
        self.seed(first)
        _, second = self.create_project()
        with patch('backend.agent.runtime.complete',return_value=DONE) as model:
            result = self.chat(second,'그 자료는?')[1]
            self.assertEqual(result['memory']['loaded_turns'],0)
            self.assertEqual(result['sources'],[])
            self.assertNotIn('https://kosis.kr/t1',str(model.call_args.args[0]))
            calls = model.call_count
            self.assertEqual(self.chat(first,session_id=second['session_id'])[0],409)
            self.assertEqual(model.call_count,calls)

    def test_db_reinitialization_preserves_memory(self):
        _, project = self.create_project()
        self.seed(project)
        init_db()
        loaded, _ = memory.load(project['project_id'],project['session_id'])
        self.assertEqual(loaded['turns'][0]['user'],'통계 1개')
        self.assertEqual(loaded['last_source_ids'],['statistics:101:T1'])

    def test_changed_conditions_revalidate_previous_sources(self):
        _, project = self.create_project()
        self.seed(project)
        with patch('backend.agent.runtime.complete',return_value=DONE), patch('backend.agent.runtime.run_tool'):
            result = self.chat(project,'2025년 자료만 사용해',constraints={'date_to':'2025-12-31'})[1]
        self.assertFalse(result['checks']['passed'])
        self.assertEqual(result['checks']['valid_counts']['statistics'],0)
        self.assertEqual(result['sources'],[])
        self.assertEqual(result['constraints']['minimum_counts']['statistics'],1)
        self.assertEqual(result['checks']['evaluations'][0]['date_status'],'outside')

    def test_failed_model_does_not_overwrite_previous_memory(self):
        _, project = self.create_project()
        self.seed(project)
        _, before = memory.load(project['project_id'],project['session_id'])
        with patch('backend.agent.runtime.complete',side_effect=ModelError('GMS_TIMEOUT','시간 초과')):
            result = self.chat(project)[1]
        self.assertEqual(result['status'],'partial')
        self.assertFalse(result['memory']['saved'])
        self.assertEqual(memory.load(project['project_id'],project['session_id'])[1],before)

    def test_recent_turn_limit(self):
        _, project = self.create_project()
        with patch('backend.agent.runtime.complete',return_value=DONE):
            for index in range(8):
                self.chat(project,f'인사 {index}')
        loaded, _ = memory.load(project['project_id'],project['session_id'])
        self.assertEqual(len(loaded['turns']),memory.MAX_TURNS)
        self.assertEqual(loaded['turns'][0]['user'],'인사 2')
        self.assertEqual(loaded['turns'][-1]['user'],'인사 7')

    def test_concurrent_writer_cannot_silently_overwrite(self):
        _, project = self.create_project()
        previous, token = memory.load(project['project_id'],project['session_id'])
        result = {'status':'completed','response':'첫 답변','run_id':'r1','sources':[]}
        memory.save(project['project_id'],project['session_id'],token,previous,'질문1',result)
        with self.assertRaises(memory.MemoryConflict):
            memory.save(project['project_id'],project['session_id'],token,previous,'질문2',result)
        loaded, _ = memory.load(project['project_id'],project['session_id'])
        self.assertEqual(loaded['turns'][0]['user'],'질문1')

    def test_broken_memory_returns_safe_conflict_without_model_call(self):
        _, project = self.create_project()
        for invalid in ['broken',json.dumps({'version':1,'session_id':project['session_id'],
                                            'turns':'wrong','sources':[],'constraints':{}})]:
            with self.subTest(invalid=invalid):
                with connect() as connection:
                    connection.execute('UPDATE projects SET memory_json=? WHERE project_id=?',(invalid,project['project_id']))
                with patch('backend.agent.runtime.complete') as model:
                    self.assertEqual(self.chat(project)[0],409)
                    model.assert_not_called()

    def test_memory_size_and_source_count_are_bounded(self):
        _, project = self.create_project()
        previous, token = memory.load(project['project_id'],project['session_id'])
        sources = [{**STAT,'source_id':f'statistics:101:T{i}','kind':'statistics',
                    'table_id':f'T{i}','contents':'가'*4000} for i in range(45)]
        result = {'status':'completed','response':'답'*5000,'run_id':'r1','sources':sources}
        memory.save(project['project_id'],project['session_id'],token,previous,'질문',result)
        loaded, encoded = memory.load(project['project_id'],project['session_id'])
        self.assertLessEqual(len(encoded.encode('utf-8')),memory.MAX_BYTES)
        self.assertLessEqual(len(loaded['sources']),memory.MAX_SOURCES)
        self.assertEqual(len(loaded['turns'][0]['assistant']),memory.MAX_TEXT)
        self.assertTrue(set(loaded['last_source_ids']).issubset({item['source_id'] for item in loaded['sources']}))


if __name__ == '__main__':
    unittest.main(verbosity=2)
