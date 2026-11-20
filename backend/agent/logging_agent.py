"""구독한 이벤트만 SQLite에 저장한다. Main·Tool·LLM을 호출하지 않는다."""
import json

from ..db import connect


class LoggingAgent:
    def consume(self, event):
        with connect(timeout=0.2) as connection:
            connection.execute('''
                INSERT OR IGNORE INTO runs
                    (run_id, project_id, session_id, status, created_at)
                SELECT ?, project_id, session_id, 'running', ? FROM projects
                WHERE project_id=? AND session_id=?
            ''', (event['run_id'],event['timestamp'],event['project_id'],event['session_id']))
            run = connection.execute('SELECT project_id,session_id FROM runs WHERE run_id=?',
                                     (event['run_id'],)).fetchone()
            if run is None or (run['project_id'],run['session_id']) != (event['project_id'],event['session_id']):
                raise ValueError('Event scope mismatch')
            connection.execute('''
                INSERT INTO execution_logs
                    (event_id,run_id,seq,event_type,stage,timestamp,payload_json)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT(event_id) DO NOTHING
            ''', (event['event_id'],event['run_id'],event['seq'],event['event_type'],event['stage'],
                  event['timestamp'],json.dumps(event,ensure_ascii=False)))
            if event['event_type'] == 'RUN_FINISHED':
                connection.execute('UPDATE runs SET status=?,finished_at=?,elapsed_ms=? WHERE run_id=?',
                                   (event['status'],event['timestamp'],event['elapsed_ms'],event['run_id']))
        return True
