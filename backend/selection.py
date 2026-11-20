"""사용자의 명시적 아이디어 선택. 모델 호출 없이 Memory와 이벤트만 갱신한다."""
import json
from copy import deepcopy
from datetime import datetime
from uuid import uuid4

from .agent import memory
from .agent.draft import build, DraftError
from .agent.persona import needs_draft
from .agent.events import EventStream
from .projects import KST


class SelectionError(Exception):
    def __init__(self, code, safe_message):
        self.code, self.safe_message = code, safe_message
        super().__init__(safe_message)


def confirm(project, request, bus):
    run_id = uuid4().hex
    events = EventStream(bus,project,run_id)
    events.emit('REQUEST_RECEIVED','request',input_summary={'intent':'select_idea'},
                decision_reason='사용자가 ID로 명시한 후보만 선택하며 LLM 추측을 사용하지 않음')
    try:
        previous, token = memory.load(project['project_id'],project['session_id'])
        latest = previous.get('latest_draft')
        if not latest:
            raise SelectionError('IDEA_DRAFT_MISSING','먼저 같은 프로젝트에서 아이디어 후보가 있는 초안을 생성하세요.')
        if latest.get('run_id') != request.draft_run_id:
            raise SelectionError('IDEA_DRAFT_CHANGED','아이디어 후보가 갱신됐습니다. 최신 후보를 확인한 뒤 선택하세요.')
        if needs_draft(previous,latest['document']):
            raise SelectionError('IDEA_PERSONA_CHANGED','페르소나가 변경됐습니다. 초안을 다시 생성한 뒤 새 후보를 선택하세요.')
        timestamp = datetime.now(KST).isoformat()
        choice = {'selected_idea_id':request.selected_idea_id,'reason':request.reason,
                  'selected_at':timestamp,'origin_draft_run_id':request.draft_run_id}
        try:
            draft = build(json.dumps(latest['document'],ensure_ascii=False),previous.get('sources',[]),choice)
        except (DraftError,KeyError):
            raise SelectionError('IDEA_SELECTION_INVALID','후보·출처 또는 선택 사유를 확인하세요. 임의 링크·인증정보는 입력하지 마세요.') from None
        updated = deepcopy(previous)
        updated['latest_draft']['selection'] = choice
        updated['updated_at'] = timestamp
        memory.commit(project['project_id'],project['session_id'],token,updated,timestamp)
    except (SelectionError,memory.MemoryConflict) as error:
        code = error.code if isinstance(error,SelectionError) else 'MEMORY_CONFLICT'
        events.emit('IDEA_SELECTION_FAILED','selection',status='failed',error_code=code,
                    decision_reason='초안 버전·출처·입력 또는 Memory 충돌 검사에서 중단')
        events.emit('RUN_FINISHED','request',status='failed',error_code=code)
        raise
    draft['run_id'] = latest['run_id']
    events.emit('IDEA_SELECTED','selection',status='completed',output_summary={
        'selected_idea_id':request.selected_idea_id,'draft_run_id':latest['run_id'],
        'selection_requires_regeneration':draft['selection_requires_regeneration']},
        decision_reason='명시한 후보 ID를 저장함. 문서 전체 승인이나 사실 검증으로 간주하지 않음')
    events.emit('RESPONSE_GENERATED','response',status='completed',output_summary={
        'idea_selection_confirmed':True,'selection_requires_regeneration':draft['selection_requires_regeneration']})
    events.emit('RUN_FINISHED','request',status='completed')
    return {'run_id':run_id,'project_id':project['project_id'],'session_id':project['session_id'],
            'draft':draft,'memory_saved':True,'logging':bus.summary(),
            'next_action':('선택한 안에 맞춰 intent=draft로 초안을 다시 생성하세요.'
                           if draft['selection_requires_regeneration'] else
                           '선택안의 초안과 요구사항을 검토한 뒤 일정을 생성할 수 있습니다.')}
