"""가설 페르소나 생성·선택·수정. 사용자 상태를 CAS로 갱신하고 이벤트를 발행한다."""
import hashlib
import json
from copy import deepcopy
from datetime import datetime
from uuid import uuid4

from pydantic import ValidationError

from .agent import memory, runtime
from .agent.events import EventStream
from .agent.llm import ModelError
from .agent.persona import Persona, PersonaCandidates, PersonaContext, PersonaState, PersonaError, prompt, safe_content
from .projects import KST


def execute(project,request,bus,*,generate=False):
    run_id=uuid4().hex
    events=EventStream(bus,project,run_id)
    events.emit('REQUEST_RECEIVED','request',input_summary={'intent':'personas' if generate else 'select_persona'})
    try:
        previous,token=memory.load(project['project_id'],project['session_id'])
        state=PersonaState.model_validate(previous['personas']) if previous.get('personas') else None
        updated=deepcopy(previous)
        timestamp=datetime.now(KST).isoformat()
        if generate:
            if request.expected_generation_id != (state.generation_id if state else None):
                raise PersonaError('PERSONA_VERSION_CHANGED','페르소나 후보가 갱신됐습니다. 최신 상태를 확인하세요.')
            events.emit('PERSONA_GENERATION_STARTED','persona',input_summary={'model_call_limit':1})
            reply=runtime.complete([{'role':'system','content':prompt(project)}])
            if reply.get('tool_calls'):
                raise PersonaError('PERSONA_FORMAT_ERROR','페르소나 생성에서 예상하지 않은 Tool 요청을 받았습니다.')
            content=reply.get('content')
            if not isinstance(content,str) or len(content)>14000:
                raise PersonaError('PERSONA_FORMAT_ERROR','페르소나 후보 응답 형식을 확인할 수 없습니다.')
            try:
                candidates=PersonaCandidates.model_validate(json.loads(content))
            except (ValueError,TypeError):
                raise PersonaError('PERSONA_FORMAT_ERROR','고유 후보 세 개와 필수 항목을 확인할 수 없습니다.') from None
            state=PersonaState(**candidates.model_dump(),generation_id=run_id,generated_at=timestamp)
            kind='PERSONAS_GENERATED'
        else:
            if state is None:
                raise PersonaError('PERSONA_CANDIDATES_MISSING','먼저 같은 프로젝트에서 페르소나 후보를 생성하세요.')
            if state.generation_id!=request.generation_id:
                raise PersonaError('PERSONA_VERSION_CHANGED','오래된 후보입니다. 최신 페르소나를 확인한 뒤 선택하세요.')
            chosen=next(item for item in state.candidates if item.persona_id==request.selected_persona_id)
            changes=request.edits.model_dump(exclude_unset=True) if request.edits else {}
            edited=Persona.model_validate({**chosen.model_dump(),**changes})
            basis={'generation_id':state.generation_id,'persona':edited.model_dump(mode='json')}
            context_id=hashlib.sha256(json.dumps(basis,ensure_ascii=False,sort_keys=True).encode('utf-8')).hexdigest()
            state.selection=PersonaContext(**basis,context_id=context_id,reason=request.reason)
            state.selected_at=timestamp
            kind='PERSONA_SELECTED'
        payload=state.model_dump(mode='json')
        safe_content(payload)
        # 최초 요청은 Memory가 비어 있으므로 기존 저장 계약의 필수 항목을 준비한다.
        updated.setdefault('version',1)
        updated.setdefault('session_id',project['session_id'])
        updated.setdefault('turns',[])
        updated.setdefault('sources',[])
        updated.setdefault('constraints',{})
        updated['personas']=payload
        updated['updated_at']=timestamp
        memory.commit(project['project_id'],project['session_id'],token,updated,timestamp)
    except (PersonaError,ModelError,memory.MemoryConflict,ValidationError) as error:
        code=(error.code if isinstance(error,(PersonaError,ModelError)) else
              'MEMORY_CONFLICT' if isinstance(error,memory.MemoryConflict) else 'PERSONA_FORMAT_ERROR')
        events.emit('PERSONA_FAILED','persona',status='failed',error_code=code,
                    decision_reason='생성/후보 버전/형식/내용 또는 Memory 갱신 실패. 기존 상태 유지')
        events.emit('RUN_FINISHED','run',status='failed',error_code=code)
        if isinstance(error,ValidationError):
            raise PersonaError(code,'페르소나 후보 또는 수정값의 필수 항목을 확인하세요.') from None
        raise
    events.emit(kind,'persona',status='completed',output_summary={
        'generation_id':state.generation_id,'selected_persona_id':state.selection.persona.persona_id if state.selection else None,
        'candidate_count':3,'validated':False},decision_reason='조사 전 가설로 기록. 선택은 실제 사용자 검증을 뜻하지 않음')
    events.emit('RESPONSE_GENERATED','response',status='completed',output_summary={'persona_selection_required':state.selection is None})
    events.emit('RUN_FINISHED','run',status='completed')
    return {'run_id':run_id,'project_id':project['project_id'],'session_id':project['session_id'],
        'personas':payload,'memory_saved':True,'logging':bus.summary(),
        'execution_budget':{'model_calls':int(generate),'tool_executions':0},
        'next_action':'페르소나 하나를 선택·수정하세요.' if state.selection is None else
            '선택한 페르소나를 기준으로 자료를 조사하세요. 기존 초안이 있다면 다시 생성해 검토하세요.'}
