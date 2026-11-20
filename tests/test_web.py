"""화면 제공 경로·읽기 복원·편집 경계 검증. 외부 API 호출 없음."""
import asyncio
import json
import mimetypes
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_projects as support
import test_memory as memory_support
from test_draft import document
from backend.main import app
from backend.agent.memory import load
from backend.db import connect


async def raw(path,headers=None):
    events=[]
    finished=asyncio.Event()
    requested=False
    async def receive():
        nonlocal requested
        if not requested:
            requested=True
            return {'type':'http.request','body':b'','more_body':False}
        await finished.wait()
        return {'type':'http.disconnect'}
    async def send(event):
        events.append(event)
        if event['type']=='http.response.body' and not event.get('more_body',False):finished.set()
    await app({'type':'http','asgi':{'version':'3.0','spec_version':'2.4'},'http_version':'1.1','method':'GET',
        'scheme':'http','path':path,'raw_path':path.encode(),'query_string':b'','root_path':'',
        'headers':headers or [],'client':('127.0.0.1',1234),'server':('test',80)},receive,send)
    start=next(event for event in events if event['type']=='http.response.start')
    return start['status'],dict(start['headers']),b''.join(event.get('body',b'') for event in events if event['type']=='http.response.body')


class WebTests(unittest.TestCase):
    setUp=support.ProjectTests.setUp
    tearDown=support.ProjectTests.tearDown
    call=support.ProjectTests.call
    create_project=support.ProjectTests.create
    chat=memory_support.MemoryTests.chat
    seed=memory_support.MemoryTests.seed

    def test_home_assets_and_private_files(self):
        status,headers,body=asyncio.run(raw('/'))
        self.assertEqual(status,200)
        self.assertIn('기획이음',body.decode())
        self.assertIn(b"script-src 'self'",headers[b'content-security-policy'])
        self.assertEqual(asyncio.run(raw('/static/app.js'))[0],200)
        self.assertEqual(asyncio.run(raw('/static/app.css'))[0],200)
        self.assertEqual(asyncio.run(raw('/static/.env'))[0],404)
        self.assertEqual(asyncio.run(raw('/static/../.env'))[0],404)
        self.assertEqual(asyncio.run(raw('/docs/plan_request.json'))[0],404)

    def test_script_mime_does_not_depend_on_windows_registry(self):
        with patch.dict(mimetypes.types_map,{'.js':'text/plain','.mjs':'application/octet-stream','.css':'text/plain'}):
            for path, expected in [('/static/app.js',b'text/javascript'),('/static/helpers.mjs',b'text/javascript'),('/static/app.css',b'text/css')]:
                with self.subTest(path=path):
                    status,headers,_=asyncio.run(raw(path))
                    self.assertEqual(status,200)
                    self.assertTrue(headers[b'content-type'].startswith(expected))
                    self.assertEqual(headers[b'x-content-type-options'],b'nosniff')
                    self.assertEqual(headers[b'cache-control'],b'no-cache')

    def test_revalidation_keeps_script_type_and_cache_policy(self):
        _,first,_=asyncio.run(raw('/static/app.js'))
        status,headers,body=asyncio.run(raw('/static/app.js',[(b'if-none-match',first[b'etag'])]))
        self.assertEqual(status,304)
        self.assertEqual(body,b'')
        self.assertTrue(headers[b'content-type'].startswith(b'text/javascript'))
        self.assertEqual(headers[b'cache-control'],b'no-cache')

    def test_workspace_restores_draft_without_model_or_memory_write(self):
        _,project=self.create_project();self.seed(project)
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(document())}):
            self.chat(project,intent='draft')
        _,before=load(project['project_id'],project['session_id'])
        with patch('backend.agent.runtime.complete') as model:
            status,result=self.call('GET','/projects/'+project['project_id']+'/workspace')
            model.assert_not_called()
        self.assertEqual(status,200)
        self.assertEqual(result['draft']['document']['title'],document()['title'])
        self.assertEqual(len(result['sources']),1)
        self.assertEqual(load(project['project_id'],project['session_id'])[1],before)

    def test_workspace_scope_and_empty_memory(self):
        _,project=self.create_project()
        result=self.call('GET','/projects/'+project['project_id']+'/workspace')[1]
        self.assertEqual(result['turns'],[])
        self.assertIsNone(result['draft'])
        self.assertEqual(self.call('GET','/projects/'+project['project_id']+'/workspace?session_id=wrong')[0],409)
        self.assertEqual(self.call('GET','/projects/missing/workspace')[0],404)

    def test_stale_draft_is_marked_for_review(self):
        _,project=self.create_project();self.seed(project)
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(document())}):
            self.chat(project,intent='draft')
        previous,_=load(project['project_id'],project['session_id'])
        previous['constraints']['date_to']='2025-12-31'
        with connect() as connection:
            connection.execute('UPDATE projects SET memory_json=? WHERE project_id=?',(json.dumps(previous),project['project_id']))
        result=self.call('GET','/projects/'+project['project_id']+'/workspace')[1]
        self.assertTrue(result['draft_review_required'])
        self.assertIsNone(result['draft'])

    def test_edited_document_rejects_unknown_links_and_secrets_without_echo(self):
        _,project=self.create_project()
        body={'project_id':project['project_id'],'title':'검토',
              'start_at':'2026-11-20T11:00:00+09:00','end_at':'2026-11-20T12:00:00+09:00',
              'wbs':[{'task_id':'W1','task_name':'검토','estimated_minutes':60,
                      'start_at':'2026-11-20T11:00:00+09:00','end_at':'2026-11-20T12:00:00+09:00'}]}
        for value in ['https://invented.invalid','PRIVATE_TEST_TOKEN']:
            with self.subTest(value=value),patch.dict('os.environ',{'GMS_API_KEY':'PRIVATE_TEST_TOKEN'}):
                status,result=self.call('POST','/plans',{**body,'document':{'edited_markdown':value}})
            self.assertEqual(status,422)
            self.assertNotIn(value,json.dumps(result))
        self.assertEqual(self.call('GET','/plans')[1],[])
        good={**body,'sources':[{'source_url':'https://kosis.kr/t1'}],
              'document':{'edited_markdown':'확인 자료 <https://kosis.kr/t1>'}}
        self.assertEqual(self.call('POST','/plans',good)[0],201)


if __name__=='__main__':unittest.main()
