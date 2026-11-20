"""다운로드 응답·저장 데이터 일치·보호 규칙을 임시 DB에서 검사한다."""
import asyncio
import csv
import io
import json
import unittest
from unittest.mock import patch

import test_projects as support
import test_plans as plan_support
from test_web import raw
from test_draft import document
from backend import exports
from backend.db import connect


class ExportTests(unittest.TestCase):
    setUp=support.ProjectTests.setUp
    tearDown=support.ProjectTests.tearDown
    call=support.ProjectTests.call
    create_project=support.ProjectTests.create
    payload=plan_support.PlanTests.payload

    def saved(self,structured=False):
        body=self.payload()
        if structured:
            body['document']=document()
            body['sources']=[{'source_id':'statistics:101:T1','kind':'statistics','title':'청년 고용률','source_url':'https://kosis.kr/t1'}]
        return self.call('POST','/plans',body)[1]['plan']

    def test_markdown_has_structured_draft_sources_and_same_wbs(self):
        plan=self.saved(True)
        status,headers,body=asyncio.run(raw('/plans/'+plan['plan_id']+'/export/markdown'))
        self.assertEqual(status,200)
        value=body.decode('utf-8')
        self.assertIn('FR',value)
        self.assertIn('https://kosis.kr/t1',value)
        self.assertIn('저장된 WBS 첨부',value)
        self.assertNotIn('WBS 미생성',value)
        self.assertIn('예상 작업시간 합계: 60분',value)
        self.assertIn('2026-11-19 11:00',value)
        self.assertTrue(headers[b'content-type'].startswith(b'text/markdown'))
        self.assertIn(b'attachment;',headers[b'content-disposition'])
        self.assertEqual(headers[b'cache-control'],b'no-store')

    def test_csv_bom_roundtrip_matches_saved_rows_and_no_db_write(self):
        plan=self.saved()
        before=self.call('GET','/plans/'+plan['plan_id'])[1]
        status,headers,body=asyncio.run(raw('/plans/'+plan['plan_id']+'/export/csv'))
        self.assertEqual(status,200)
        self.assertTrue(body.startswith(b'\xef\xbb\xbf'))
        rows=list(csv.reader(io.StringIO(body.decode('utf-8-sig'))))
        self.assertEqual(rows[1][0],plan['wbs'][0]['task_id'])
        self.assertEqual(rows[1][2],plan['wbs'][0]['task_name'])
        self.assertEqual(int(rows[1][5]),plan['wbs'][0]['estimated_minutes'])
        self.assertEqual(headers[b'x-content-type-options'],b'nosniff')
        self.assertEqual(self.call('GET','/plans/'+plan['plan_id'])[1],before)

    def test_csv_quotes_newlines_and_prevents_formula_cells(self):
        plan=self.saved()
        plan['wbs'][0]['task_name']=' =HYPERLINK("bad")'
        plan['wbs'][0]['deliverable']='첫 줄, "인용"\n다음 줄'
        rows=list(csv.reader(io.StringIO(exports.csv_bytes(plan).decode('utf-8-sig'))))
        self.assertTrue(rows[1][2].startswith("'"))
        self.assertEqual(rows[1][7],plan['wbs'][0]['deliverable'])

    def test_manually_edited_markdown_is_preserved(self):
        plan=self.saved()
        self.call('PATCH','/plans/'+plan['plan_id'],{'document':{'edited_markdown':'# 직접 수정한 제목\n\n검토 내용입니다.'}})
        status,_,body=asyncio.run(raw('/plans/'+plan['plan_id']+'/export/markdown'))
        self.assertEqual(status,200)
        self.assertTrue(body.decode().startswith('# 직접 수정한 제목\n\n검토 내용입니다.'))

    def test_missing_or_deleted_plan_returns_404(self):
        for kind in ['csv','markdown']:
            self.assertEqual(asyncio.run(raw('/plans/missing/export/'+kind))[0],404)
        plan=self.saved()
        self.call('DELETE','/plans/'+plan['plan_id'])
        self.assertEqual(asyncio.run(raw('/plans/'+plan['plan_id']+'/export/csv'))[0],404)

    def test_broken_draft_references_and_configured_secrets_fail_closed(self):
        plan=self.saved(True)
        broken=dict(plan['document'])
        broken['source_ids']=['invented:123']
        with connect() as connection:
            connection.execute('UPDATE plans SET document_json=? WHERE plan_id=?',(json.dumps(broken),plan['plan_id']))
        status,_,_=asyncio.run(raw('/plans/'+plan['plan_id']+'/export/markdown'))
        self.assertEqual(status,409)
        plan['wbs'][0]['task_name']='PRIVATE_EXPORT_KEY'
        with patch.dict('os.environ',{'GMS_API_KEY':'PRIVATE_EXPORT_KEY'}),self.assertRaises(exports.ExportError):
            exports.csv_bytes(plan)
