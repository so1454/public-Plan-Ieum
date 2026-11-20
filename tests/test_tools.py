"""외부 API를 실제 호출하지 않고 성공·실패 분기와 비밀값 비노출을 검사한다."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.tools.kosis import search_statistics
from backend.tools.registry import catalog, run_tool

KEY = "TEST_SECRET_NEVER_RETURN"
ITEM = {"ORG_ID":"101", "TBL_ID":"TABLE1", "TBL_NM":"청년 고용률",
        "ORG_NM":"시험기관", "END_PRD_DE":"2026", "LINK_URL":"https://kosis.kr/example"}


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"KOSIS_API_KEY": KEY})
        self.env.start()
        self.http = patch("backend.tools.kosis.requests.get")
        self.get = self.http.start()
        self.response = Mock(status_code=200)
        self.response.json.return_value = [ITEM]
        self.get.return_value = self.response

    def tearDown(self):
        self.http.stop()
        self.env.stop()

    def assert_failure(self, result, code, retryable=False):
        self.assertEqual(set(result), {"ok", "data", "error", "meta"})
        self.assertFalse(result["ok"])
        self.assertIsNone(result["data"])
        self.assertEqual(result["error"]["code"], code)
        self.assertEqual(result["error"]["retryable"], retryable)
        self.assertTrue(result["meta"]["query_id"])
        self.assertNotIn(KEY, json.dumps(result))

    def test_success_contract_and_request_options(self):
        result = run_tool("search_statistics", {"query":" 청년 고용 "})
        self.assertTrue(result["ok"])
        self.assertIsNone(result["error"])
        self.assertEqual(result["data"][0]["table_id"], "TABLE1")
        self.assertEqual(result["meta"]["count"], 1)
        params = self.get.call_args.kwargs["params"]
        self.assertEqual(params["searchNm"], "청년 고용")
        self.assertEqual(params["jsonVD"], "Y")
        self.assertNotIn(KEY, json.dumps(result))

    def test_invalid_inputs_never_call_api(self):
        for args in [{}, {"query":" "}, {"query":2}, {"query":"x","limit":True},
                     {"query":"x","limit":0}, {"query":"x","limit":11},
                     {"query":"x","date_from":"2026"}]:
            self.assert_failure(run_tool("search_statistics", args), "INVALID_INPUT")
        self.get.assert_not_called()

    def test_missing_key_never_calls_api(self):
        with patch.dict(os.environ, {"KOSIS_API_KEY":""}):
            self.assert_failure(search_statistics(query="청년"), "API_KEY_MISSING")
        self.get.assert_not_called()

    def test_empty_list_and_provider_no_result(self):
        for body in [[], {"err":"30","errMsg":KEY}]:
            self.response.json.return_value = body
            self.assert_failure(search_statistics(query="청년"), "NO_RESULTS")

    def test_provider_error_codes(self):
        mapping = {"10":("AUTH_ERROR",False),"11":("AUTH_ERROR",False),"12":("AUTH_ERROR",False),
                   "20":("INVALID_INPUT",False),"21":("INVALID_INPUT",False),
                   "40":("RATE_LIMIT",False),"41":("RATE_LIMIT",False),"42":("AUTH_ERROR",False),
                   "50":("API_ERROR",True),"999":("API_ERROR",False)}
        for provider_code, (code, retry) in mapping.items():
            self.response.json.return_value = {"err":provider_code,"errMsg":KEY}
            self.assert_failure(search_statistics(query="청년"), code, retry)

    def test_http_status_mapping(self):
        for status, code, retry in [(401,"AUTH_ERROR",False),(403,"AUTH_ERROR",False),
                                     (429,"RATE_LIMIT",False),(500,"API_ERROR",True),(400,"API_ERROR",False)]:
            self.response.status_code = status
            self.assert_failure(search_statistics(query="청년"), code, retry)

    def test_transport_and_parse_errors(self):
        for error, code, retry in [(requests.Timeout(KEY),"TIMEOUT",True),
                                   (requests.ConnectionError(KEY),"API_ERROR",True),
                                   (requests.RequestException(KEY),"API_ERROR",False)]:
            self.get.side_effect = error
            self.assert_failure(search_statistics(query="청년"), code, retry)
        self.get.side_effect = None
        self.response.json.side_effect = ValueError(KEY)
        self.assert_failure(search_statistics(query="청년"), "PARSE_ERROR")

    def test_missing_fields_duplicates_and_local_limit(self):
        self.response.json.return_value = [{}, ITEM, ITEM, {**ITEM,"TBL_ID":"TABLE2"},
                                          {**ITEM,"TBL_ID":"TABLE3","LINK_URL":"javascript:bad"}]
        result = search_statistics(query="청년",limit=1)
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["data"]),1)
        self.assertEqual(result["meta"]["excluded_missing_fields"],2)
        self.response.json.return_value = [{}]
        self.assert_failure(search_statistics(query="청년"), "MISSING_FIELD")

    def test_unknown_tool_bad_arguments_and_catalog(self):
        self.assert_failure(run_tool("eval",{}), "INVALID_INPUT")
        self.assert_failure(run_tool("search_statistics",[]), "INVALID_INPUT")
        spec = catalog()[0]["function"]
        self.assertEqual(spec["name"],"search_statistics")
        self.assertIn("query",spec["parameters"]["required"])
        self.assertFalse(spec["parameters"]["additionalProperties"])
        self.get.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
