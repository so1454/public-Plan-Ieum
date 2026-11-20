"""프로젝트 저장·조회. HTTP나 LLM을 몰라도 동작하는 데이터 계층."""
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from .db import connect
from .schemas import ProjectIn

KST = timezone(timedelta(hours=9))


def as_project(row) -> dict:
    result = dict(row)
    result["conditions"] = json.loads(result.pop("conditions_json"))
    result.pop("memory_json")
    return result


def create_project(project: ProjectIn) -> dict:
    project_id = uuid4().hex
    timestamp = datetime.now(KST).isoformat()
    with connect() as connection:
        connection.execute("""
            INSERT INTO projects
                (project_id, title, issue, conditions_json, memory_json,
                 session_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            project_id, project.title, project.issue,
            json.dumps(project.conditions, ensure_ascii=False), "{}",
            uuid4().hex, timestamp, timestamp,
        ))
        row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ?", (project_id,)
        ).fetchone()
    return as_project(row)


def list_projects() -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM projects ORDER BY created_at DESC, project_id DESC"
        ).fetchall()
    return [as_project(row) for row in rows]


def get_project(project_id: str) -> dict | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ?", (project_id,)
        ).fetchone()
    return as_project(row) if row is not None else None
