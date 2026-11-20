"""실행 로그 목록·상세·삭제. 로그 삭제는 계획과 Memory를 건드리지 않는다."""
import json

from .db import connect


def list_runs(project_id=None, session_id=None, limit=50, offset=0):
    clauses, values = [], []
    for key, value in [('project_id',project_id),('session_id',session_id)]:
        if value is not None:
            clauses.append(f'r.{key}=?')
            values.append(value)
    where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
    with connect() as connection:
        rows = connection.execute('''
            SELECT r.*, (SELECT count(*) FROM execution_logs e WHERE e.run_id=r.run_id) AS event_count
            FROM runs r
        ''' + where + ' ORDER BY r.created_at DESC,r.run_id DESC LIMIT ? OFFSET ?',
            (*values,limit,offset)).fetchall()
    return [dict(row) for row in rows]


def get_run(run_id):
    with connect() as connection:
        row = connection.execute('SELECT * FROM runs WHERE run_id=?',(run_id,)).fetchone()
        if row is None:
            return None
        events = [json.loads(item['payload_json']) for item in connection.execute(
            'SELECT payload_json FROM execution_logs WHERE run_id=? ORDER BY seq',(run_id,))]
    problems = [{'seq':event['seq'],'stage':event['stage'],'event_type':event['event_type'],
                 'error_code':event['error_code'],'decision_reason':event['decision_reason']}
                for event in events if event['error_code'] or event['status'] in {'failed','unmet'}]
    return {**dict(row),'event_count':len(events),'events':events,'problems':problems,
            'complete':bool(events and events[0]['event_type']=='REQUEST_RECEIVED'
                            and events[-1]['event_type']=='RUN_FINISHED'
                            and [event['seq'] for event in events] == list(range(1,len(events)+1)))}


def delete_run(run_id):
    with connect() as connection:
        return connection.execute('DELETE FROM runs WHERE run_id=?',(run_id,)).rowcount == 1
