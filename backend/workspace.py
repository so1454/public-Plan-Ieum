"""화면 초기 복원용 읽기. 모델 호출·Memory 갱신은 하지 않는다."""
import json

from pydantic import ValidationError

from .agent import memory
from .agent.constraints import SEARCH_TOOLS, evaluate
from .agent.draft import build, DraftError
from .agent.persona import context, needs_draft
from .schemas import SearchConstraints


def snapshot(project):
    previous, _ = memory.load(project['project_id'],project['session_id'])
    sources = previous.get('sources',[])
    configured = {key:value for key,value in project.get('conditions',{}).items() if key in SearchConstraints.model_fields}
    configured.update(previous.get('constraints',{}))
    constraints = SearchConstraints.model_validate(configured).model_dump(mode='json')
    evidence = [{'tool_name':tool,'result':{'data':[item for item in sources if item['kind']==kind],'meta':{}}}
                for kind,tool in SEARCH_TOOLS.items()]
    checks = evaluate(evidence,constraints)
    unverified=previous.get('unverified_conditions',[])
    checks['unverified_project_conditions']=[item['span'] for item in unverified]
    latest, draft, needs_review = previous.get('latest_draft'), None, False
    if latest:
        try:
            draft = build(json.dumps(latest['document'],ensure_ascii=False),checks['valid_sources'],latest.get('selection'))
            draft['run_id'] = latest['run_id']
            draft['persona_review_required']=needs_draft(previous,draft['document'])
            needs_review = (not checks['passed'] or bool(unverified) or draft['selection_requires_regeneration']
                            or draft['persona_review_required'])
        except (DraftError,KeyError,TypeError):
            needs_review = True
    return {'project_id':project['project_id'],'session_id':project['session_id'],
            'turns':previous.get('turns',[]),'sources':checks['valid_sources'],
            'constraints':constraints,'checks':{key:value for key,value in checks.items() if key!='valid_sources'},
            'draft':draft,'draft_review_required':needs_review,
            'personas':previous.get('personas'),'persona_selection_required':bool(previous.get('personas') and context(previous) is None)}
