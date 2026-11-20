"""검증한 실제 API 스냅샷을 복원한다. 새 API/GMS 호출은 하지 않는다.

기존 데이터 삭제는 --replace 옵션을 명시한 경우에만 수행한다.
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend import config
from backend.db import database_path,init_db

TABLES=('projects','runs','execution_logs','plans')

def restore(replace=False):
    target=database_path().resolve()
    if not target.is_relative_to(ROOT.resolve()):
        raise SystemExit('프로젝트 폴더 밖의 DB는 초기화하지 않습니다.')
    data=json.loads((ROOT/'data/demo_seed.json').read_text(encoding='utf-8'))
    if len(data['tables']['projects'])!=3 or len(data['tables']['plans'])!=3:
        raise SystemExit('검증한 예시 3개의 스냅샷이 아닙니다.')
    init_db()
    with sqlite3.connect(target,timeout=10) as connection:
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('BEGIN IMMEDIATE')
        before={name:connection.execute('SELECT COUNT(*) FROM '+name).fetchone()[0] for name in TABLES}
        if any(before.values()) and not replace:
            raise SystemExit('기존 데이터가 있습니다. 전체 삭제 후 복원하려면 --replace를 명시하세요.')
        for name in reversed(TABLES):connection.execute('DELETE FROM '+name)
        for name in TABLES:
            columns=[row[1] for row in connection.execute('PRAGMA table_info('+name+')')]
            rows=data['tables'][name]
            sql='INSERT INTO '+name+' ('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')'
            connection.executemany(sql,[[row[column] for column in columns] for row in rows])
        assert not connection.execute('PRAGMA foreign_key_check').fetchall()
        after={name:connection.execute('SELECT COUNT(*) FROM '+name).fetchone()[0] for name in TABLES}
        connection.commit()
        connection.execute('VACUUM')
    # 이전 브라우저 탭의 앱 임시 입력도 다음 새로고침 때 한 번 정리한다.
    from uuid import uuid4
    revision={'revision':uuid4().hex,'created_from':data['verified_at']}
    (ROOT/'frontend/dataset-version.json').write_text(json.dumps(revision,indent=2),encoding='utf-8')
    print(json.dumps({'before':before,'after':after,'source':'verified real API snapshot; no fresh network calls'},ensure_ascii=False))
    return {'before':before,'after':after}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replace',action='store_true',help='기존 프로젝트·계획·대화·일정·로그를 모두 삭제하고 예시 3개로 교체')
    restore(parser.parse_args().replace)
