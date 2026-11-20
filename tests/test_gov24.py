"""정부24의 제한된 로컬 검색과 페이지·실패 계약을 가짜 HTTP로 검증한다."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.tools.gov24 import PAGE_SIZE, search_public_services
from backend.tools.registry import catalog, run_tool

KEY = "GOV24_TEST_SECRET_NEVER_RETURN"
ITEM = {"서비스ID":"S1", "서비스명":"청년 지원", "지원대상":"미취업 청년",
        "지원내용":"고용 교육", "상세조회URL":"https://plus.gov.kr/example"}
OTHER = {**ITEM,"서비스ID":"other","서비스명":"주택 지원","지원대상":"가구","지원내용":"주거"}


def response(data=None, status=200):
    r = Mock(status_code=status)
    r.json.return_value = {"data":data or []}
    return r


class Gov24Tests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"GOV24_API_KEY": KEY})
        self.env.start()
        self.http = patch("backend.tools.gov24.requests.get")
        self.get = self.http.start()
        self.get.return_value = response([ITEM])

    def tearDown(self):
        self.http.stop()
        self.env.stop()

    def test_registry_success_and_no_unverified_filter_sent(self):
        result = run_tool("search_public_services", {"query":" 청년 고용 "})
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"][0]["service_id"],"S1")
        self.assertEqual(result["meta"]["pages_scanned"],[1])
        self.assertEqual(set(self.get.call_args.kwargs["params"]),{"serviceKey","page","perPage","returnType"})
        self.assertNotIn(KEY,json.dumps(result))
        self.assertIn("search_public_services",[x["function"]["name"] for x in catalog()])

    def test_missing_key_and_invalid_input_no_calls(self):
        for args in [{"query":" "},{"query":"청년","max_pages":6},{"query":"청년","limit":True},
                     {"query":"청년","region":"서울"}]:
            self.assertEqual(run_tool("search_public_services",args)["error"]["code"],"INVALID_INPUT")
        with patch.dict(os.environ,{"GOV24_API_KEY":""}):
            self.assertEqual(search_public_services(query="청년")["error"]["code"],"API_KEY_MISSING")
        self.get.assert_not_called()

    def test_all_words_and_no_results_with_bounded_pages(self):
        self.get.return_value = response([OTHER]*PAGE_SIZE)
        result = search_public_services(query="청년 고용",max_pages=2)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"],"NO_RESULTS")
        self.assertEqual(result["meta"]["pages_scanned"],[1,2])
        self.assertEqual(result["meta"]["stop_reason"],"page_limit")
        self.assertEqual(self.get.call_count,2)

    def test_next_page_dedup_and_early_result_limit(self):
        self.get.side_effect = [response([ITEM]+[OTHER]*(PAGE_SIZE-1)),
                                response([ITEM,{**ITEM,"서비스ID":"S2"}])]
        result = search_public_services(query="청년",limit=2,max_pages=5)
        self.assertTrue(result["ok"])
        self.assertEqual([x["service_id"] for x in result["data"]],["S1","S2"])
        self.assertEqual(result["meta"]["stop_reason"],"result_limit")
        self.assertEqual(self.get.call_count,2)

    def test_http_failure_preserves_partial_data(self):
        self.get.side_effect = [response([ITEM]+[OTHER]*(PAGE_SIZE-1)),response(status=429)]
        result = search_public_services(query="청년",max_pages=2)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"],"RATE_LIMIT")
        self.assertFalse(result["error"]["retryable"])
        self.assertEqual(len(result["data"]),1)
        self.assertTrue(result["meta"]["partial"])
        self.assertEqual(result["meta"]["pages_requested"],[1,2])
        self.assertEqual(result["meta"]["pages_scanned"],[1])

    def test_missing_source_excluded(self):
        self.get.return_value = response([{**ITEM,"상세조회URL":"javascript:bad"}])
        result = search_public_services(query="청년")
        self.assertEqual(result["error"]["code"],"MISSING_FIELD")
        self.assertEqual(result["meta"]["excluded_missing_fields"],1)

    def test_auth_timeout_parse_and_bad_shape(self):
        self.get.return_value = response(status=403)
        self.assertEqual(search_public_services(query="청년")["error"]["code"],"AUTH_ERROR")
        self.get.side_effect = requests.Timeout(KEY)
        result = search_public_services(query="청년")
        self.assertTrue(result["error"]["retryable"])
        self.assertNotIn(KEY,json.dumps(result))
        self.get.side_effect = None
        r = response()
        r.json.side_effect = ValueError(KEY)
        self.get.return_value = r
        self.assertEqual(search_public_services(query="청년")["error"]["code"],"PARSE_ERROR")
        r.json.side_effect = None
        r.json.return_value = {"message":KEY}
        result = search_public_services(query="청년")
        self.assertEqual(result["error"]["code"],"API_ERROR")
        self.assertNotIn(KEY,json.dumps(result))


if __name__ == "__main__":
    unittest.main(verbosity=2)
