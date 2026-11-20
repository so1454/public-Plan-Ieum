"""SQLite 연결과 초기화. 기존 데이터는 삭제하지 않는다."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def database_path() -> Path:
    return Path(os.getenv("GIHOEK_DB_PATH", str(ROOT / "data" / "gihoek.sqlite3")))


@contextmanager
def connect(timeout=5):
    connection = sqlite3.connect(database_path(), timeout=timeout)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_db() -> None:
    database_path().parent.mkdir(parents=True, exist_ok=True)
    with connect() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                project_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                issue TEXT NOT NULL,
                conditions_json TEXT NOT NULL,
                memory_json TEXT NOT NULL,
                session_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS plans (
                plan_id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(project_id),
                title TEXT NOT NULL,
                document_json TEXT NOT NULL,
                sources_json TEXT NOT NULL,
                wbs_json TEXT NOT NULL,
                start_at TEXT NOT NULL,
                end_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        connection.execute('''
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(project_id),
                session_id TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                finished_at TEXT,
                elapsed_ms INTEGER
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS execution_logs (
                event_id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                seq INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                stage TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                UNIQUE(run_id, seq)
            )
        ''')
        connection.execute('CREATE INDEX IF NOT EXISTS runs_project_session ON runs(project_id,session_id,created_at)')


if __name__ == "__main__":
    init_db()
    print("SQLite 테이블 준비 완료. 기존 데이터는 유지됩니다.")
