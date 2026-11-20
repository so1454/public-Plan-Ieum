"""실제 FastAPI ASGI 앱과 임시 SQLite로 검증. 서버 포트·외부 API 불필요."""
import asyncio
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.db import database_path, init_db
from backend.main import app


async def call_api(method, path, data=None):
    parsed = urlsplit(path)
    body = b"" if data is None else json.dumps(data).encode("utf-8")
    events = []

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        events.append(message)

    await app({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": method, "scheme": "http", "path": parsed.path,
        "raw_path": parsed.path.encode(), "query_string": parsed.query.encode(), "root_path": "",
        "headers": [(b"content-type", b"application/json")],
        "client": ("127.0.0.1", 1234), "server": ("test", 80),
    }, receive, send)
    status = next(e["status"] for e in events if e["type"] == "http.response.start")
    content = b"".join(e.get("body", b"") for e in events if e["type"] == "http.response.body")
    return status, json.loads(content) if content else None


class ProjectTests(unittest.TestCase):
    def setUp(self):
        parent = ROOT / "tmp"
        parent.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="test_projects_", dir=parent)
        assert Path(self.temp.name).resolve().is_relative_to(parent.resolve())
        self.config = patch.dict(os.environ, {"GIHOEK_DB_PATH": str(Path(self.temp.name) / "test.sqlite3")})
        self.config.start()
        init_db()

    def tearDown(self):
        self.config.stop()
        self.temp.cleanup()

    def call(self, method, path, data=None):
        return asyncio.run(call_api(method, path, data))

    def create(self):
        return self.call("POST", "/projects", {
            "title": " 청년 고용 기획 ", "issue": "직무 전환 지원 부족",
            "conditions": {"region": "전국"},
        })

    def test_create_list_detail_and_kst(self):
        status, saved = self.create()
        self.assertEqual(status, 201)
        self.assertEqual(saved["title"], "청년 고용 기획")
        self.assertTrue(saved["created_at"].endswith("+09:00"))
        self.assertTrue(saved["session_id"])
        self.assertEqual(self.call("GET", "/projects"), (200, [saved]))
        self.assertEqual(self.call("GET", "/projects/" + saved["project_id"]), (200, saved))

    def test_reinitialization_preserves_saved_project(self):
        _, saved = self.create()
        init_db()
        # 독립 연결에서도 확인해 메모리 딕셔너리가 아닌 실제 파일 저장임을 검사한다.
        with closing(sqlite3.connect(database_path())) as connection:
            count = connection.execute("SELECT count(*) FROM projects").fetchone()[0]
        self.assertEqual(count, 1)
        self.assertEqual(self.call("GET", "/projects")[1][0]["project_id"], saved["project_id"])

    def test_blank_title_rejected_without_insert(self):
        status, _ = self.call("POST", "/projects", {"title": "   ", "issue": "문제"})
        self.assertEqual(status, 422)
        self.assertEqual(self.call("GET", "/projects"), (200, []))

    def test_missing_issue_rejected(self):
        self.assertEqual(self.call("POST", "/projects", {"title": "제목"})[0], 422)

    def test_not_found(self):
        self.assertEqual(self.call("GET", "/projects/missing")[0], 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)
