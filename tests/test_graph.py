"""실제 LangGraph에서 조건 판정·분기·재계획 상한을 가짜 모델/Tool로 검증한다."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.agent.constraints import evaluate
from backend.agent.graph import run_graph
from backend.agent.runtime import SYSTEM
from backend.agent.llm import ModelError
from backend.schemas import SearchConstraints

PROJECT={"project_id":"P1","session_id":"S1"}
STAT={"org_id":"101","table_id":"T1","title":"청년 고용률",
      "period_end":"2026","source_url":"https://kosis.kr/t1"}


def success(items):
    return {"ok":True,"data":items,"error":None,"meta":{}}


def failure(code,retry=False):
    return {"ok":False,"data":None,"error":{"code":code,"safe_message":"검증용 오류","retryable":retry},"meta":{}}


def call(query="청년 고용",identifier="c1"):
    return {"role":"assistant","content":None,"tool_calls":[{"id":identifier,"type":"function",
        "function":{"name":"search_statistics","arguments":json.dumps({"query":query,"limit":2})}}]}


def done(text="확인 완료"):
    return {"role":"assistant","content":text}


def constraints(**kwargs):
    return SearchConstraints(**kwargs).model_dump(mode="json")


class ConstraintTests(unittest.TestCase):
    def test_unique_ids_and_detail_are_not_double_counted(self):
        paper={"article_id":"ART1","title":"청년 연구","source_url":"https://kci.go.kr/1"}
        records=[{"tool_name":"search_research","result":success([paper,paper])},
                 {"tool_name":"get_research_detail","result":success([{**paper,"abstract_available":True}])}]
        check=evaluate(records,constraints(minimum_counts={"research":2},require_research_detail=True))
        self.assertEqual(check["valid_counts"]["research"],1)
        self.assertFalse(check["passed"])
        self.assertTrue(check["valid_sources"][0]["abstract_available"])

    def test_source_types_are_not_substitutable(self):
        records=[{"tool_name":"search_statistics","result":success([STAT])}]
        check=evaluate(records,constraints(minimum_counts={"research":1}))
        self.assertEqual(check["missing_counts"]["research"],1)
        self.assertEqual(check["valid_counts"]["statistics"],1)

    def test_period_precision_and_boundaries(self):
        records=[{"tool_name":"search_statistics","result":success([STAT])}]
        check=evaluate(records,constraints(minimum_counts={"statistics":1},date_from="2026-06-01",date_to="2026-11-19"))
        self.assertEqual(check["evaluations"][0]["date_status"],"unknown_boundary")
        self.assertFalse(check["passed"])
        check=evaluate(records,constraints(minimum_counts={"statistics":1},date_from="2026-01-01",date_to="2026-12-31"))
        self.assertTrue(check["passed"])
        check=evaluate(records,constraints(minimum_counts={"statistics":1},date_to="2025-12-31"))
        self.assertEqual(check["evaluations"][0]["date_status"],"outside")

    def test_gov24_date_and_missing_date(self):
        service={"service_id":"S1","title":"청년 지원","source_url":"https://plus.gov.kr/1","updated_at":"20261110202941"}
        records=[{"tool_name":"search_public_services","result":success([service])}]
        rule=constraints(minimum_counts={"public_services":1},date_from="2026-11-01",date_to="2026-11-19")
        self.assertTrue(evaluate(records,rule)["passed"])
        records[0]["result"]["data"][0].pop("updated_at")
        self.assertEqual(evaluate(records,rule)["evaluations"][0]["date_status"],"unknown")

    def test_missing_link_terms_and_doi_duplicates(self):
        records=[{"tool_name":"search_statistics","result":success([
            {**STAT,"title":"주택 통계"},{**STAT,"table_id":"T2","source_url":"javascript:bad"}])}]
        check=evaluate(records,constraints(minimum_counts={"statistics":1},required_terms=["청년","고용"]))
        self.assertFalse(check["passed"])
        self.assertEqual(check["valid_counts"]["statistics"],0)
        paper={"title":"연구","doi":"10.1234/test","source_url":"https://kci.go.kr/1"}
        records=[{"tool_name":"search_research","result":success([
            {**paper,"article_id":"ART1"},{**paper,"article_id":"ART2"}])}]
        self.assertEqual(evaluate(records,constraints())["valid_counts"]["research"],1)


class GraphTests(unittest.TestCase):
    def run_graph(self,model,tool,rule=None,project=None):
        return run_graph("청년 고용 통계 조사",project or PROJECT,rule,
                         model=model,tool_runner=tool,system=SYSTEM)

    def test_initial_success_without_replan(self):
        model=Mock(side_effect=[call(),done()])
        result=self.run_graph(model,Mock(return_value=success([STAT])),{"minimum_counts":{"statistics":1}})
        self.assertEqual(result["status"],"completed")
        self.assertEqual(result["replan_count"],0)
        stages=[x["stage"] for x in result["trace"]]
        for name in ["analysis","plan","execute","judge","response"]:
            self.assertIn(name,stages)

    def test_insufficient_then_replan_keeps_conditions_and_accumulates(self):
        model=Mock(side_effect=[call(),done("1건"),call("청년 취업","c2"),done("2건")])
        tool=Mock(side_effect=[success([STAT]),success([{**STAT,"table_id":"T2","source_url":"https://kosis.kr/t2"}])])
        rule={"minimum_counts":{"statistics":2},"required_terms":["청년","고용"],
              "date_from":"2026-01-01","date_to":"2026-12-31"}
        result=self.run_graph(model,tool,rule)
        self.assertTrue(result["checks"]["passed"])
        self.assertEqual(result["replan_count"],1)
        self.assertEqual(result["checks"]["valid_counts"]["statistics"],2)
        replan=next(x for x in result["trace"] if x["stage"]=="replan")
        self.assertEqual(replan["preserved_constraints"],result["constraints"])
        self.assertEqual(tool.call_count,2)

    def test_replan_limit_and_same_success_result_cache(self):
        model=Mock(side_effect=[call(identifier=f"c{i}") if i%2==0 else done("1건") for i in range(6)]+[done("부족")])
        tool=Mock(return_value=success([STAT]))
        result=self.run_graph(model,tool,{"minimum_counts":{"statistics":2}})
        self.assertEqual(result["status"],"limit_reached")
        self.assertEqual(result["replan_count"],2)
        self.assertEqual(result["checks"]["missing_counts"]["statistics"],1)
        self.assertEqual(tool.call_count,1)
        self.assertIn("조건 미충족",result["response"])

    def test_no_results_can_recover_with_new_search(self):
        model=Mock(side_effect=[call(),done("없음"),call("다른 검색어","c2"),done("확보")])
        tool=Mock(side_effect=[failure("NO_RESULTS"),success([STAT])])
        result=self.run_graph(model,tool,{"minimum_counts":{"statistics":1}})
        self.assertEqual(result["status"],"completed")
        self.assertEqual(result["replan_count"],1)
        self.assertTrue(result["errors"][0]["resolved"])

    def test_auth_error_does_not_replan_same_provider(self):
        model=Mock(side_effect=[call(),done("인증 필요"),done("설정 확인")])
        tool=Mock(return_value=failure("AUTH_ERROR"))
        result=self.run_graph(model,tool,{"minimum_counts":{"statistics":1}})
        self.assertEqual(result["replan_count"],0)
        self.assertEqual(tool.call_count,1)
        self.assertEqual(result["execution_budget"]["stop_reason"],"required_provider_blocked")

    def test_timeout_retries_once_separately_from_replan(self):
        tool=Mock(side_effect=[failure("TIMEOUT",True),success([STAT])])
        result=self.run_graph(Mock(side_effect=[call(),done()]),tool,{"minimum_counts":{"statistics":1}})
        self.assertEqual(result["status"],"completed")
        self.assertEqual(result["execution_budget"]["retry_count"],1)
        self.assertEqual(result["replan_count"],0)

    def test_fixed_query_change_never_executes_tool(self):
        model=Mock(side_effect=[call("임의 변경",f"c{i}") if i%2==0 else done() for i in range(6)]+[done()])
        tool=Mock()
        result=self.run_graph(model,tool,{"minimum_counts":{"statistics":1},"fixed_queries":{"statistics":"청년 고용"}})
        tool.assert_not_called()
        self.assertEqual(result["constraints"]["fixed_queries"]["statistics"],"청년 고용")
        self.assertEqual(result["replan_count"],2)

    def test_partial_override_preserves_other_project_counts(self):
        project={**PROJECT,"conditions":{"minimum_counts":{"statistics":2,"research":1}}}
        model=Mock(return_value=done("없음"))
        result=self.run_graph(model,Mock(),{"minimum_counts":{"research":0}},project)
        self.assertEqual(result["constraints"]["minimum_counts"]["statistics"],2)
        self.assertEqual(result["constraints"]["minimum_counts"]["research"],0)

    def test_empty_final_answer_is_not_completed(self):
        result=self.run_graph(Mock(return_value=done("")),Mock(),{})
        self.assertEqual(result["status"],"partial")
        self.assertEqual(result["errors"][0]["code"],"EMPTY_RESPONSE")

    def test_final_model_failure_is_not_completed(self):
        model=Mock(side_effect=[call(),call(identifier="c2"),call(identifier="c3"),call(identifier="c4"),
                               ModelError("GMS_TIMEOUT","모델 응답 시간 초과")])
        result=self.run_graph(model,Mock(return_value=success([STAT])),{"minimum_counts":{"statistics":1}})
        self.assertEqual(result["status"],"partial")
        self.assertEqual(result["errors"][-1]["code"],"GMS_TIMEOUT")


if __name__ == "__main__":
    unittest.main(verbosity=2)
