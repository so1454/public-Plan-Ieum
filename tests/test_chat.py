"""모델·Tool HTTP를 대신 호출하지 않고 기본 연결 순서와 API를 검증한다."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_projects as support
from backend.agent.llm import ModelError, complete
from backend.agent.runtime import execute_chat, MAX_TOOL_ROUNDS

PROJECT={"project_id":"P1","session_id":"S1"}
ITEM={"article_id":"ART123","title":"논문 후보","source_url":"https://www.kci.go.kr/example"}
OK={"ok":True,"data":[ITEM],"error":None,"meta":{"count":1}}


def tool_message(name="search_research", args=None, identifier="call1"):
    return {"role":"assistant","content":None,"tool_calls":[{"id":identifier,"type":"function",
        "function":{"name":name,"arguments":json.dumps(args or {"query":"청년"})}}]}


class RuntimeTests(unittest.TestCase):
    @patch("backend.agent.runtime.run_tool",return_value=OK)
    @patch("backend.agent.runtime.complete")
    def test_selection_execution_and_tool_result_return(self,model,tool):
        model.side_effect=[tool_message(),{"role":"assistant","content":"출처: https://www.kci.go.kr/example"}]
        result=execute_chat("논문 찾아줘",PROJECT)
        self.assertEqual(result["status"],"completed")
        tool.assert_called_once_with("search_research",{"query":"청년","limit":3})
        returned=model.call_args_list[1].args[0][-1]
        self.assertEqual(returned["role"],"tool")
        self.assertEqual(returned["tool_call_id"],"call1")
        self.assertEqual(json.loads(returned["content"]),OK)
        tool_trace=next(item for item in result["trace"] if item["stage"]=="tool")
        self.assertEqual(tool_trace["arguments"],{"query":"청년","limit":3})

    @patch("backend.agent.runtime.run_tool")
    @patch("backend.agent.runtime.complete",return_value={"role":"assistant","content":"안녕하세요."})
    def test_no_tool_greeting(self,model,tool):
        self.assertEqual(execute_chat("안녕",PROJECT)["status"],"completed")
        tool.assert_not_called()

    @patch("backend.agent.runtime.run_tool",return_value=OK)
    @patch("backend.agent.runtime.complete")
    def test_search_id_passes_to_detail_and_success_is_cached(self,model,tool):
        model.side_effect=[tool_message(),tool_message(identifier="call2"),
            tool_message("get_research_detail",{"article_id":"ART123"},"call3"),
            {"role":"assistant","content":"조회 완료"}]
        result=execute_chat("논문 상세도 확인",PROJECT)
        self.assertEqual(tool.call_count,2)
        self.assertTrue(any(x.get("cache_hit") for x in result["trace"]))
        self.assertEqual(tool.call_args.args[1],{"article_id":"ART123"})

    @patch("backend.agent.runtime.run_tool")
    @patch("backend.agent.runtime.complete")
    def test_invented_detail_id_is_not_executed(self,model,tool):
        model.side_effect=[tool_message("get_research_detail",{"article_id":"ART999"}),
            {"role":"assistant","content":"검색부터 필요합니다."}]
        result=execute_chat("논문 상세 확인",PROJECT)
        tool.assert_not_called()
        self.assertEqual(result["errors"][0]["code"],"INVALID_INPUT")

    @patch("backend.agent.runtime.run_tool")
    @patch("backend.agent.runtime.complete")
    def test_tool_failure_is_returned_to_model(self,model,tool):
        tool.return_value={"ok":False,"data":None,"error":{"code":"AUTH_ERROR","safe_message":"인증 필요","retryable":False},"meta":{}}
        model.side_effect=[tool_message(),{"role":"assistant","content":"인증 설정을 확인하세요."}]
        result=execute_chat("검색",PROJECT)
        self.assertEqual(result["status"],"partial")
        self.assertEqual(result["errors"][0]["code"],"AUTH_ERROR")

    @patch("backend.agent.runtime.complete",side_effect=ModelError("GMS_AUTH_ERROR","모델 인증 확인"))
    def test_model_error_is_safe(self,model):
        result=execute_chat("안녕",PROJECT)
        self.assertEqual(result["status"],"failed")
        self.assertEqual(result["errors"][0]["code"],"GMS_AUTH_ERROR")

    @patch("backend.agent.runtime.run_tool",return_value=OK)
    @patch("backend.agent.runtime.complete")
    def test_bounded_tool_rounds(self,model,tool):
        model.side_effect=[tool_message(identifier=f"c{i}") for i in range(MAX_TOOL_ROUNDS)]+[
            {"role":"assistant","content":"현재 결과를 안내합니다."}]
        result=execute_chat("검색",PROJECT)
        self.assertEqual(result["status"],"limit_reached")
        self.assertIsNone(model.call_args.args[1])
        self.assertEqual(tool.call_count,1)

    @patch("backend.agent.runtime.complete",return_value={"role":"assistant","content":"출처 https://invented.invalid/data"})
    def test_unreturned_source_is_removed(self,model):
        result=execute_chat("안녕",PROJECT)
        self.assertNotIn("invented.invalid",result["response"])
        self.assertEqual(result["status"],"partial")


class ClientTests(unittest.TestCase):
    @patch.dict(os.environ,{"GMS_API_KEY":"SECRET_TEST_KEY","GMS_BASE_URL":"https://example.invalid/v1","GMS_MODEL":"gpt-5-nano"})
    @patch("backend.agent.llm.requests.post")
    def test_http_error_body_is_never_exposed(self,post):
        post.return_value=Mock(status_code=401,text="SECRET_TEST_KEY")
        with self.assertRaises(ModelError) as caught:
            complete([])
        self.assertEqual(caught.exception.code,"GMS_AUTH_ERROR")
        self.assertNotIn("SECRET",str(caught.exception))

    @patch.dict(os.environ,{"GMS_API_KEY":"x","GMS_BASE_URL":"https://example.invalid/v1","GMS_MODEL":"gpt-5-nano"})
    @patch("backend.agent.llm.requests.post")
    def test_incomplete_response_rejected(self,post):
        response=Mock(status_code=200)
        response.json.return_value={"choices":[{"finish_reason":"length","message":{"content":"중간에 잘림"}}]}
        post.return_value=response
        with self.assertRaises(ModelError): complete([])


class ChatApiTests(unittest.TestCase):
    setUp=support.ProjectTests.setUp
    tearDown=support.ProjectTests.tearDown
    call=support.ProjectTests.call
    create_project=support.ProjectTests.create

    @patch("backend.agent.runtime.complete",return_value={"role":"assistant","content":"안녕하세요."})
    def test_chat_uses_project_session(self,model):
        _,project=self.create_project()
        status,result=self.call("POST","/chat",{"project_id":project["project_id"],"message":"안녕"})
        self.assertEqual(status,200)
        self.assertEqual(result["session_id"],project["session_id"])
        self.assertEqual(result["tool_results"],[])

    @patch("backend.agent.runtime.complete")
    def test_missing_project_wrong_session_and_empty_message(self,model):
        self.assertEqual(self.call("POST","/chat",{"project_id":"missing","message":"안녕"})[0],404)
        _,project=self.create_project()
        self.assertEqual(self.call("POST","/chat",{"project_id":project["project_id"],"session_id":"wrong","message":"안녕"})[0],409)
        self.assertEqual(self.call("POST","/chat",{"project_id":project["project_id"],"message":" "})[0],422)
        model.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
