"""기획서·WBS 저장과 조회. 겹침은 저장을 막지 않는 경고로 반환한다."""
import json
from datetime import datetime
from uuid import uuid4

from .db import connect
from .projects import KST
from .schemas import PlanIn, PlanPatch


class ProjectNotFound(Exception):
    pass


class PlanNotFound(Exception):
    pass


def as_plan(row) -> dict:
    result = dict(row)
    for field in ("document", "sources", "wbs"):
        result[field] = json.loads(result.pop(field + "_json"))
    return result


def overlaps(left: dict, right: dict) -> bool:
    # 타임존이 달라도 실제 시각으로 비교한다. 맞닿은 구간은 겹치지 않는다.
    return (datetime.fromisoformat(left["start_at"]) < datetime.fromisoformat(right["end_at"])
            and datetime.fromisoformat(right["start_at"]) < datetime.fromisoformat(left["end_at"]))


def overlap_warnings(plan_id: str, tasks: list[dict], stored: list[dict]) -> list[dict]:
    warnings = []
    for index, task in enumerate(tasks):
        candidates = [(plan_id, previous, "same_plan") for previous in tasks[:index]]
        candidates += [(plan["plan_id"], other, "saved_plan")
                       for plan in stored for other in plan["wbs"]]
        for other_plan_id, other, kind in candidates:
            if overlaps(task, other):
                warnings.append({
                    "task_id": task["task_id"],
                    "conflicting_plan_id": other_plan_id,
                    "conflicting_task_id": other["task_id"],
                    "conflict_type": kind,
                    "message": "작업 시간이 겹칩니다. 계획은 저장되었습니다.",
                })
    return warnings


def create_plan(plan: PlanIn) -> dict:
    plan_id = uuid4().hex
    timestamp = datetime.now(KST).isoformat()
    data = plan.model_dump(mode="json")
    with connect() as connection:
        # 겹침 확인과 저장을 같은 쓰기 트랜잭션으로 처리한다.
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM projects WHERE project_id = ?",
                              (plan.project_id,)).fetchone() is None:
            raise ProjectNotFound
        stored = [as_plan(row) for row in connection.execute("SELECT * FROM plans").fetchall()]
        warnings = overlap_warnings(plan_id, data["wbs"], stored)
        connection.execute("""
            INSERT INTO plans (plan_id, project_id, title, document_json, sources_json,
                wbs_json, start_at, end_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (plan_id, plan.project_id, plan.title,
              json.dumps(data["document"], ensure_ascii=False),
              json.dumps(data["sources"], ensure_ascii=False),
              json.dumps(data["wbs"], ensure_ascii=False),
              data["start_at"], data["end_at"], timestamp, timestamp))
        row = connection.execute("SELECT * FROM plans WHERE plan_id = ?", (plan_id,)).fetchone()
    return {"plan": as_plan(row), "overlap_warnings": warnings}


def list_plans(project_id: str | None = None) -> list[dict]:
    sql, args = "SELECT * FROM plans", ()
    if project_id is not None:
        sql += " WHERE project_id = ?"
        args = (project_id,)
    with connect() as connection:
        rows = connection.execute(sql + " ORDER BY created_at DESC, plan_id DESC", args).fetchall()
    return [as_plan(row) for row in rows]


def get_plan(plan_id: str) -> dict | None:
    with connect() as connection:
        row = connection.execute("SELECT * FROM plans WHERE plan_id = ?", (plan_id,)).fetchone()
    return as_plan(row) if row is not None else None


def update_plan(plan_id: str, changes: PlanPatch) -> dict:
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM plans WHERE plan_id = ?", (plan_id,)).fetchone()
        if row is None:
            raise PlanNotFound
        existing = as_plan(row)
        # PATCH의 생략된 항목은 유지하고, 합친 결과를 생성 때와 같은 규칙으로 검사한다.
        merged = {field: existing[field] for field in PlanIn.model_fields}
        merged.update(changes.model_dump(exclude_unset=True, mode="json"))
        validated = PlanIn.model_validate(merged)
        data = validated.model_dump(mode="json")
        stored = [as_plan(item) for item in connection.execute(
            "SELECT * FROM plans WHERE plan_id != ?", (plan_id,)
        ).fetchall()]
        warnings = overlap_warnings(plan_id, data["wbs"], stored)
        connection.execute("""
            UPDATE plans SET title = ?, document_json = ?, sources_json = ?,
                wbs_json = ?, start_at = ?, end_at = ?, updated_at = ?
            WHERE plan_id = ?
        """, (validated.title, json.dumps(data["document"], ensure_ascii=False),
              json.dumps(data["sources"], ensure_ascii=False),
              json.dumps(data["wbs"], ensure_ascii=False),
              data["start_at"], data["end_at"], datetime.now(KST).isoformat(), plan_id))
        updated = connection.execute("SELECT * FROM plans WHERE plan_id = ?", (plan_id,)).fetchone()
    return {"plan": as_plan(updated), "overlap_warnings": warnings}


def delete_plan(plan_id: str) -> bool:
    with connect() as connection:
        result = connection.execute("DELETE FROM plans WHERE plan_id = ?", (plan_id,))
    return result.rowcount > 0
