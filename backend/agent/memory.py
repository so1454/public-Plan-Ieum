"""프로젝트·세션별 최근 대화 Memory. 실행 로그와 분리하며 CAS로 덮어쓰기를 막는다."""
import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone

from ..db import connect
from .persona import PersonaState, safe_content, PersonaError
from pydantic import ValidationError

MAX_TURNS = 6
MAX_SOURCES = 40
MAX_TEXT = 4000
MAX_BYTES = 160_000


class MemoryConflict(Exception):
    pass


def load(project_id, session_id):
    with connect() as connection:
        row = connection.execute(
            'SELECT memory_json FROM projects WHERE project_id=? AND session_id=?',
            (project_id, session_id),
        ).fetchone()
    if row is None:
        raise MemoryConflict('프로젝트와 세션을 다시 확인하세요.')
    token = row['memory_json']
    try:
        data = json.loads(token)
        if not isinstance(data, dict):
            raise ValueError
        if data and (data.get('version') != 1 or data.get('session_id') != session_id):
            raise ValueError
        if data:
            if not isinstance(data.get('turns'), list) or not isinstance(data.get('sources'), list) or not isinstance(data.get('constraints'), dict):
                raise ValueError
            if any(not isinstance(turn, dict) or not isinstance(turn.get('user'), str) or
                   not isinstance(turn.get('assistant'), str) for turn in data['turns']):
                raise ValueError
            if data.get('personas'):
                state=PersonaState.model_validate(data['personas'])
                safe_content(state.model_dump(mode='json'))
            if any(not isinstance(item, dict) or not isinstance(item.get('source_id'), str) or
                   item.get('kind') not in {'statistics','public_services','research'} for item in data['sources']):
                raise ValueError
            unverified=data.get('unverified_conditions',[])
            if not isinstance(unverified,list) or any(not isinstance(item,dict) or
                item.get('kind') not in {'region','target','eligibility','other'} or
                not isinstance(item.get('span'),str) or not isinstance(item.get('reason'),str) for item in unverified):
                raise ValueError
    except (ValueError, TypeError, ValidationError, PersonaError):
        raise MemoryConflict('저장된 대화 Memory 형식을 확인하세요.') from None
    return data, token


def save(project_id, session_id, token, previous, message, result):
    if result['status'] == 'failed' or result.get('execution_budget', {}).get('stop_reason') == 'model_error':
        return False
    timestamp = datetime.now(timezone(timedelta(hours=9))).isoformat()
    turns = previous.get('turns', []) + [{
        'user': message[:MAX_TEXT], 'assistant': result['response'][:MAX_TEXT],
        'run_id': result['run_id'], 'status': result['status'], 'saved_at': timestamp,
    }]
    # 기존 자료는 유지하되 같은 ID의 최신 조회 결과로 갱신한다.
    sources = {item['source_id']: deepcopy(item) for item in previous.get('sources', [])}
    for item in result['sources']:
        sources[item['source_id']] = deepcopy(item)
    data = {'version': 1, 'session_id': session_id, 'updated_at': timestamp,
            'turns': turns[-MAX_TURNS:], 'sources': list(sources.values())[-MAX_SOURCES:],
            'last_source_ids': [item['source_id'] for item in result['sources']],
            'constraints': result.get('constraints', {})}
    data['unverified_conditions']=result.get('request_analysis',{}).get('unverified',previous.get('unverified_conditions',[]))
    if previous.get('personas'):
        data['personas']=deepcopy(previous['personas'])
    if result.get('draft'):
        data['latest_draft'] = {'document':result['draft']['document'],
                                'source_ids':result['draft']['source_ids'],'run_id':result['run_id'],
                                'user_confirmed':False,'selection':result['draft'].get('selection')}
    elif previous.get('latest_draft'):
        data['latest_draft'] = previous['latest_draft']
    # 긴 메타데이터가 들어와도 저장 크기와 다음 프롬프트 크기는 유한하게 유지한다.
    def encode():
        return json.dumps(data, ensure_ascii=False)
    encoded = encode()
    while len(encoded.encode('utf-8')) > MAX_BYTES and data['sources']:
        data['sources'].pop(0)
        encoded = encode()
    while len(encoded.encode('utf-8')) > MAX_BYTES and data['turns']:
        data['turns'].pop(0)
        encoded = encode()
    retained = {item['source_id'] for item in data['sources']}
    data['last_source_ids'] = [identifier for identifier in data['last_source_ids'] if identifier in retained]
    encoded = encode()
    commit(project_id, session_id, token, data, timestamp)
    return True


def commit(project_id, session_id, token, data, timestamp):
    """조회한 버전과 같을 때만 저장한다. 선택 확정도 대화 갱신과 같은 CAS를 사용한다."""
    encoded = json.dumps(data, ensure_ascii=False)
    if len(encoded.encode('utf-8')) > MAX_BYTES:
        raise MemoryConflict('저장할 Memory가 허용 크기를 초과했습니다. 자료와 대화를 검토하세요.')
    with connect() as connection:
        cursor = connection.execute(
            'UPDATE projects SET memory_json=?, updated_at=? '
            'WHERE project_id=? AND session_id=? AND memory_json=?',
            (encoded, timestamp, project_id, session_id, token),
        )
        if cursor.rowcount != 1:
            raise MemoryConflict('같은 프로젝트의 대화가 먼저 갱신됐습니다. 최신 상태에서 다시 요청하세요.')
