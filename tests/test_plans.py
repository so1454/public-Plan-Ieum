"""계획 저장·일정 검증·실제 WBS 구간 겹침을 임시 DB에서 검사한다."""
import unittest
from copy import deepcopy

import test_projects as project_test_support
from backend.db import init_db


class PlanTests(unittest.TestCase):
    setUp = project_test_support.ProjectTests.setUp
    tearDown = project_test_support.ProjectTests.tearDown
    call = project_test_support.ProjectTests.call
    create_project = project_test_support.ProjectTests.create

    def payload(self):
        _, project = self.create_project()
        return {
            "project_id": project["project_id"], "title": "청년 고용 사전기획",
            "start_at": "2026-11-19T11:00:00+09:00", "end_at": "2026-11-19T15:00:00+09:00",
            "document": {"overview": "교육용 사업계획서 초안"}, "sources": [],
            "wbs": [{"task_id": "W01", "task_name": "자료 조사",
                "start_at": "2026-11-19T11:00:00+09:00", "end_at": "2026-11-19T12:00:00+09:00",
                "estimated_minutes": 60}],
        }

    def test_save_list_detail_and_persistence(self):
        payload = self.payload()
        status, result = self.call("POST", "/plans", payload)
        self.assertEqual(status, 201)
        self.assertEqual(result["overlap_warnings"], [])
        plan = result["plan"]
        init_db()
        self.assertEqual(self.call("GET", "/plans")[1], [plan])
        self.assertEqual(self.call("GET", "/plans/" + plan["plan_id"]), (200, plan))
        self.assertEqual(self.call("GET", "/plans?project_id=" + payload["project_id"])[1], [plan])
        self.assertEqual(self.call("GET", "/plans?project_id=other")[1], [])

    def test_overlap_warns_but_both_are_saved(self):
        payload = self.payload()
        _, first = self.call("POST", "/plans", payload)
        payload["wbs"][0]["start_at"] = "2026-11-19T11:30:00+09:00"
        status, second = self.call("POST", "/plans", payload)
        self.assertEqual(status, 201)
        warning = second["overlap_warnings"][0]
        self.assertEqual(warning["conflicting_plan_id"], first["plan"]["plan_id"])
        self.assertEqual(warning["conflict_type"], "saved_plan")
        self.assertEqual(len(self.call("GET", "/plans")[1]), 2)

    def test_touching_tasks_and_overall_envelopes_do_not_warn(self):
        payload = self.payload()
        self.call("POST", "/plans", payload)
        payload["wbs"][0].update(start_at="2026-11-19T12:00:00+09:00", end_at="2026-11-19T13:00:00+09:00")
        self.assertEqual(self.call("POST", "/plans", payload)[1]["overlap_warnings"], [])

    def test_internal_overlap_warns(self):
        payload = self.payload()
        other = deepcopy(payload["wbs"][0])
        other["task_id"] = "W02"
        payload["wbs"].append(other)
        status, result = self.call("POST", "/plans", payload)
        self.assertEqual(status, 201)
        self.assertEqual(result["overlap_warnings"][0]["conflict_type"], "same_plan")

    def test_invalid_dates_rejected(self):
        payload = self.payload()
        for value in ["2026-11-19T10:00:00+09:00", "2026-11-19T11:00:00+09:00", "2026-11-19T15:00:00"]:
            with self.subTest(end_at=value):
                payload["end_at"] = value
                self.assertEqual(self.call("POST", "/plans", payload)[0], 422)
        self.assertEqual(self.call("GET", "/plans")[1], [])

    def test_wbs_outside_plan_and_duplicate_ids_rejected(self):
        payload = self.payload()
        payload["wbs"][0]["end_at"] = "2026-11-19T16:00:00+09:00"
        self.assertEqual(self.call("POST", "/plans", payload)[0], 422)
        payload["wbs"][0]["end_at"] = "2026-11-19T12:00:00+09:00"
        payload["wbs"].append(deepcopy(payload["wbs"][0]))
        self.assertEqual(self.call("POST", "/plans", payload)[0], 422)

    def test_missing_project_and_missing_plan(self):
        payload = self.payload()
        payload["project_id"] = "missing"
        self.assertEqual(self.call("POST", "/plans", payload)[0], 404)
        self.assertEqual(self.call("GET", "/plans/missing")[0], 404)

    def test_timezone_and_midnight_overlap(self):
        payload = self.payload()
        payload.update(start_at="2026-11-19T23:00:00+09:00", end_at="2026-11-20T02:00:00+09:00")
        payload["wbs"][0].update(start_at="2026-11-19T23:30:00+09:00", end_at="2026-11-20T00:30:00+09:00")
        self.call("POST", "/plans", payload)
        # UTC 입력도 같은 실제 구간이면 겹쳐야 한다.
        payload["wbs"][0].update(start_at="2026-11-19T15:00:00Z", end_at="2026-11-19T16:00:00Z")
        status, result = self.call("POST", "/plans", payload)
        self.assertEqual(status, 201)
        self.assertTrue(result["overlap_warnings"])
        self.assertTrue(result["plan"]["wbs"][0]["start_at"].endswith("+09:00"))

    def test_patch_title_preserves_other_fields_and_excludes_itself(self):
        _, result = self.call("POST", "/plans", self.payload())
        original = result["plan"]
        status, updated = self.call("PATCH", "/plans/" + original["plan_id"], {"title": "수정한 기획"})
        self.assertEqual(status, 200)
        self.assertEqual(updated["overlap_warnings"], [])
        self.assertEqual(updated["plan"]["title"], "수정한 기획")
        for field in ["plan_id", "project_id", "document", "sources", "wbs", "start_at", "end_at", "created_at"]:
            self.assertEqual(updated["plan"][field], original[field])
        self.assertEqual(self.call("GET", "/plans")[1], [updated["plan"]])

    def test_patch_overlap_recomputed_and_removed(self):
        payload = self.payload()
        _, first = self.call("POST", "/plans", payload)
        _, second = self.call("POST", "/plans", payload)
        path = "/plans/" + second["plan"]["plan_id"]
        status, updated = self.call("PATCH", path, {"title": "제목만 수정"})
        self.assertEqual(status, 200)
        self.assertEqual(len(updated["overlap_warnings"]), 1)
        self.assertEqual(updated["overlap_warnings"][0]["conflicting_plan_id"], first["plan"]["plan_id"])
        tasks = deepcopy(payload["wbs"])
        tasks[0].update(start_at="2026-11-19T12:00:00+09:00", end_at="2026-11-19T13:00:00+09:00")
        status, updated = self.call("PATCH", path, {"wbs": tasks})
        self.assertEqual(status, 200)
        self.assertEqual(updated["overlap_warnings"], [])
        self.assertEqual(len(self.call("GET", "/plans")[1]), 2)

    def test_patch_invalid_merged_schedule_does_not_change_saved_plan(self):
        _, result = self.call("POST", "/plans", self.payload())
        original = result["plan"]
        path = "/plans/" + original["plan_id"]
        for change in [{"end_at": "2026-11-19T10:00:00+09:00"},
                       {"start_at": "2026-11-19T11:30:00+09:00"},
                       {"title": None}, {}, {"title": "  "}, {"wbs": []},
                       {"project_id": "other"}]:
            with self.subTest(change=change):
                self.assertEqual(self.call("PATCH", path, change)[0], 422)
                self.assertEqual(self.call("GET", path)[1], original)

    def test_patch_missing_plan(self):
        self.assertEqual(self.call("PATCH", "/plans/missing", {"title": "수정"})[0], 404)

    def test_delete_plan_only_and_repeat_returns_404(self):
        payload = self.payload()
        _, first = self.call("POST", "/plans", payload)
        _, second = self.call("POST", "/plans", payload)
        path = "/plans/" + first["plan"]["plan_id"]
        self.assertEqual(self.call("DELETE", path), (204, None))
        self.assertEqual(self.call("GET", path)[0], 404)
        self.assertEqual(self.call("DELETE", path)[0], 404)
        self.assertEqual(self.call("GET", "/plans")[1], [second["plan"]])
        self.assertEqual(len(self.call("GET", "/projects")[1]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
