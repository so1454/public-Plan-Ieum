"""KCI 검색·상세의 XML 계약과 안전한 실패 처리를 가짜 HTTP로 검증한다."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.tools.kci import get_research_detail, search_research
from backend.tools.registry import catalog, run_tool

KEY = "KCI_TEST_SECRET_NEVER_RETURN"
ARTICLE = '''<record><journalInfo><pub-year>2025</pub-year><pub-mon>3</pub-mon>
<journal-name>시험 학술지</journal-name></journalInfo><articleInfo article-id="ART123">
<title-group><article-title lang="original">청년 고용 연구</article-title></title-group>
<url>https://www.kci.go.kr/example</url><doi></doi>
<abstract-group><abstract lang="original">초록 본문은 반환하지 않습니다.</abstract></abstract-group>
</articleInfo></record>'''


def xml(records=ARTICLE,total="1"):
    return ('<MetaData><inputData><key>'+KEY+'</key></inputData><outputData><result><total>'
            +total+'</total></result>'+records+'</outputData></MetaData>').encode()


class KciToolTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{"KCI_API_KEY":KEY})
        self.env.start()
        self.http=patch("backend.tools.kci.requests.get")
        self.get=self.http.start()
        self.response=Mock(status_code=200,content=xml())
        self.get.return_value=self.response

    def tearDown(self):
        self.http.stop()
        self.env.stop()

    def test_search_normalized_and_local_limit(self):
        self.response.content=xml(ARTICLE+ARTICLE.replace("ART123","ART124"))
        result=run_tool("search_research",{"query":"청년","limit":1})
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["data"]),1)
        self.assertEqual(result["meta"]["received_count"],2)
        self.assertEqual(result["data"][0]["publication_date"],"2025-03")
        self.assertEqual(result["data"][0]["date_precision"],"month")
        self.assertIsNone(result["data"][0]["doi"])
        self.assertNotIn(KEY,json.dumps(result))
        self.assertEqual(self.get.call_args.kwargs["params"]["title"],"청년")

    def test_detail_uses_id_and_only_reports_abstract_metadata(self):
        result=run_tool("get_research_detail",{"article_id":"ART123"})
        self.assertTrue(result["ok"])
        item=result["data"][0]
        self.assertEqual(item["article_id"],"ART123")
        self.assertTrue(item["abstract_available"])
        self.assertGreater(item["abstract_metadata"][0]["characters"],0)
        self.assertNotIn("초록 본문은 반환하지 않습니다.",json.dumps(result,ensure_ascii=False))
        self.assertEqual(self.get.call_args.kwargs["params"]["id"],"ART123")

    def test_invalid_inputs_and_missing_key_never_call(self):
        for name,args in [("search_research",{}),("search_research",{"query":" "}),
                          ("get_research_detail",{"article_id":"1"}),
                          ("get_research_detail",{"article_id":"ART123","query":"x"})]:
            self.assertEqual(run_tool(name,args)["error"]["code"],"INVALID_INPUT")
        with patch.dict(os.environ,{"KCI_API_KEY":""}):
            self.assertEqual(search_research(query="청년")["error"]["code"],"API_KEY_MISSING")
        self.get.assert_not_called()

    def test_zero_results_vs_unexpected_missing_records(self):
        self.response.content=xml("","0")
        self.assertEqual(search_research(query="x")["error"]["code"],"NO_RESULTS")
        self.assertEqual(get_research_detail(article_id="ART123")["error"]["code"],"NO_RESULTS")
        self.response.content=b'<MetaData><outputData/></MetaData>'
        self.assertEqual(search_research(query="x")["error"]["code"],"API_ERROR")

    def test_xml_auth_error_does_not_leak_key(self):
        self.response.content=('<error>등록되지 않은 key 입니다 '+KEY+'</error>').encode()
        result=search_research(query="청년")
        self.assertEqual(result["error"]["code"],"AUTH_ERROR")
        self.assertNotIn(KEY,json.dumps(result))

    def test_result_message_without_total(self):
        template='<MetaData><outputData><result><resultMsg>{}</resultMsg></result></outputData></MetaData>'
        for message,code in [('No Data','NO_RESULTS'),('검색결과 없음','NO_RESULTS'),('검색 결과가 없습니다.','NO_RESULTS'),
                             ('등록되지 않은 key 입니다','AUTH_ERROR'),('알 수 없는 메시지','API_ERROR')]:
            self.response.content=template.format(message).encode()
            self.assertEqual(search_research(query="x")["error"]["code"],code)

    def test_wrong_detail_id_and_missing_source(self):
        self.assertEqual(get_research_detail(article_id="ART999")["error"]["code"],"API_ERROR")
        self.response.content=xml(ARTICLE.replace('https://www.kci.go.kr/example',''))
        self.assertEqual(search_research(query="청년")["error"]["code"],"MISSING_FIELD")

    def test_year_precision_and_namespaces(self):
        self.response.content=xml(ARTICLE.replace('<pub-mon>3</pub-mon>','')).replace(
            b'<MetaData>',b'<MetaData xmlns="urn:kci">')
        result=search_research(query="청년")
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"][0]["publication_date"],"2025")
        self.assertEqual(result["data"][0]["date_precision"],"year")

    def test_parse_timeout_and_http_errors(self):
        for content in [b'<broken',b'<html/>',b'<!DOCTYPE a><MetaData/>']:
            self.response.content=content
            self.assertEqual(search_research(query="x")["error"]["code"],"PARSE_ERROR")
        self.get.side_effect=requests.Timeout(KEY)
        result=search_research(query="청년")
        self.assertEqual(result["error"]["code"],"TIMEOUT")
        self.assertTrue(result["error"]["retryable"])
        self.get.side_effect=None
        for status,code in [(403,"AUTH_ERROR"),(429,"RATE_LIMIT"),(500,"API_ERROR")]:
            self.response.status_code=status
            self.assertEqual(search_research(query="청년")["error"]["code"],code)

    def test_registered_specs_distinguish_search_and_detail(self):
        specs={x["function"]["name"]:x["function"] for x in catalog()}
        self.assertEqual(len(specs),4)
        self.assertIn("query",specs["search_research"]["parameters"]["required"])
        self.assertIn("article_id",specs["get_research_detail"]["parameters"]["required"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
