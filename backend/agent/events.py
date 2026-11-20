"""요청별 이벤트 버스. 발행자는 구독자의 구현을 몰라도 된다."""
import os
import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from time import monotonic
from uuid import uuid4


def redact(value):
    if isinstance(value, dict):
        return {str(key): '[REDACTED]' if re.search(r'key|token|password|secret|authorization', str(key), re.I)
                else redact(item) for key, item in list(value.items())[:60]}
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value[:40]]
    if isinstance(value, str):
        for name in ('GMS_API_KEY','GOV24_API_KEY','KOSIS_API_KEY','KCI_API_KEY'):
            secret = os.getenv(name, '').strip()
            if secret:
                value = value.replace(secret, '[REDACTED]')
        value = re.sub(r'(?i)(api[_-]?key|token|password|secret|authorization)\s*[:=]\s*[^\s&,;]+',
                       r'\1=[REDACTED]', value)
        return value[:1000]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return type(value).__name__


class EventBus:
    def __init__(self):
        self.subscribers = []
        self.disabled = set()
        self.published = 0
        self.persisted = 0
        self.failures = 0

    def subscribe(self, callback):
        self.subscribers.append(callback)

    def publish(self, event):
        self.published += 1
        acknowledged = False
        for index, callback in enumerate(self.subscribers):
            if index in self.disabled:
                continue
            try:
                acknowledged |= callback(deepcopy(event)) is True
            except Exception:
                # 저장 실패가 반복되어 매 이벤트마다 DB timeout을 기다리지 않게 한다.
                self.disabled.add(index)
                self.failures += 1
        self.persisted += int(acknowledged)

    def summary(self):
        status = 'saved' if self.published and self.persisted == self.published else (
            'partial' if self.persisted else 'unavailable')
        return {'status':status, 'published_events':self.published, 'saved_events':self.persisted,
                'subscriber_failures':self.failures,
                'error_code':None if status == 'saved' else ('LOG_SUBSCRIBER_MISSING' if not self.subscribers else 'LOG_SAVE_FAILED')}


class EventStream:
    def __init__(self, bus, project, run_id):
        self.bus = bus if bus is not None else EventBus()
        self.project = project
        self.run_id = run_id
        self.seq = 0
        self.started = monotonic()

    def emit(self, event_type, stage, *, status='running', tool_name=None,
             input_summary=None, output_summary=None, decision_reason=None,
             error_code=None, replan_index=0, elapsed_ms=None):
        self.seq += 1
        event = {'event_id':uuid4().hex, 'project_id':self.project['project_id'],
                 'session_id':self.project['session_id'], 'run_id':self.run_id, 'seq':self.seq,
                 'event_type':event_type, 'stage':stage,
                 'timestamp':datetime.now(timezone(timedelta(hours=9))).isoformat(),
                 'status':status, 'tool_name':tool_name,
                 'input_summary':input_summary, 'output_summary':output_summary,
                 'decision_reason':decision_reason, 'error_code':error_code,
                 'replan_index':replan_index,
                 'elapsed_ms':round((monotonic()-self.started)*1000) if elapsed_ms is None else elapsed_ms}
        self.bus.publish(redact(event))
