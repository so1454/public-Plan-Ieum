"""서비스 API 필드 발췌와 모델의 비교 제안·전환 가설을 구분한다."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_SERVICES=3
API_FIELDS=('agency','target','support_content','updated_at')


class ComparisonProposal(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    source_id: str = Field(min_length=1,max_length=180)
    strength_hypothesis: str = Field(min_length=1,max_length=220)
    improvement_proposal: str = Field(min_length=1,max_length=220)
    verification_question: str = Field(min_length=1,max_length=220)


class TransitionProposal(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    asis_hypothesis: str = Field(min_length=1,max_length=240)
    tobe_proposal: str = Field(min_length=1,max_length=240)
    verification_method: str = Field(min_length=1,max_length=240)
    source_ids: list[str] = Field(min_length=1,max_length=5)


class AnalysisProposal(BaseModel):
    model_config=ConfigDict(extra='forbid')
    service_comparisons: list[ComparisonProposal] = Field(max_length=MAX_SERVICES)
    transitions: list[TransitionProposal] = Field(min_length=1,max_length=3)

    @model_validator(mode='after')
    def unique_services(self):
        ids=[item.source_id for item in self.service_comparisons]
        if len(set(ids))!=len(ids):
            raise ValueError('서비스 비교는 고유한 출처ID를 사용하세요.')
        return self


class ServiceFact(BaseModel):
    model_config=ConfigDict(extra='forbid')
    source_id: str
    title: str
    api_fields: dict[str,str | None]
    abbreviated_fields: list[str]


class AnalysisReport(AnalysisProposal):
    service_facts: list[ServiceFact] = Field(max_length=MAX_SERVICES)
    service_status: Literal['available','no_public_services']
    scope: Literal['metadata_only'] = 'metadata_only'
    semantic_review_required: Literal[True] = True


class ComparisonError(Exception):
    pass


def service_facts(sources):
    """최대3개의 고유 서비스만 비교한다. 원래 API 데이터는 변경하지 않는다."""
    by_id={item['source_id']:item for item in sources if item.get('kind')=='public_services'}
    facts=[]
    for identifier in sorted(by_id)[:MAX_SERVICES]:
        source=by_id[identifier]
        abbreviated=[]
        def excerpt(field,maximum=800):
            original=source.get(field)
            if not isinstance(original,str) or not original.strip():
                return None
            value=' '.join(original.split())
            # 본문 링크는 임의로 활성화하지 않고 공식 source_url만 렌더링한다.
            clean=re.sub(r'(?i)https?://\S+','[상세 링크는 출처에서 확인]',value)
            if clean!=value or len(clean)>maximum:
                abbreviated.append(field)
            return clean[:maximum]
        title=excerpt('title',240) or '제목 미확인'
        fields={name:excerpt(name) for name in API_FIELDS}
        facts.append({'source_id':identifier,'title':title,'api_fields':fields,'abbreviated_fields':abbreviated})
    return facts


def normalize(value,sources):
    """저장한 API 발췌도 재계산하여 모델/저장 문서의 임의 사실 필드를 거부한다."""
    facts=service_facts(sources)
    if 'service_facts' in value or 'service_status' in value:
        report=AnalysisReport.model_validate(value)
        # 이전 비교에 새 자료가 추가돼도 원래 비교한 서비스의 발췌를 검사한다.
        ids=[item.source_id for item in report.service_facts]
        if len(ids)!=len(set(ids)) or set(ids)-{item['source_id'] for item in sources if item.get('kind')=='public_services'}:
            raise ComparisonError('저장한 비교 서비스의 출처를 찾을 수 없습니다.')
        facts=service_facts([item for item in sources if item['source_id'] in ids])
        if [item.model_dump() for item in report.service_facts]!=facts or report.service_status!=('available' if facts else 'no_public_services'):
            raise ComparisonError('API 필드 발췌가 현재 출처와 다릅니다.')
    else:
        proposal=AnalysisProposal.model_validate(value)
        report=AnalysisReport(**proposal.model_dump(),service_facts=facts,
                              service_status='available' if facts else 'no_public_services')
    if {item.source_id for item in report.service_comparisons}!={item['source_id'] for item in facts}:
        raise ComparisonError('조회된 비교 대상 서비스와 제안의 출처ID가 다릅니다.')
    known={item['source_id'] for item in sources}
    if any(set(item.source_ids)-known for item in report.transitions):
        raise ComparisonError('전환 제안의 출처ID가 현재 자료에 없습니다.')
    return report


def markdown(report,text):
    lines=['## 기존 공공서비스 비교 — API 발췌와 제안','',
        '> 최대3개 조회 후보의 비교입니다. 전체 서비스 조사나 현재 신청 가능·자격·기능 부재 검증이 아닙니다.','']
    if not report:
        return lines+['이전 초안에는 비교·전환 분석이 없습니다. 초안을 다시 생성해 검토하세요.']
    if not report.service_facts:
        lines+=['공공서비스 조회 자료가 없어 서비스 비교를 수행하지 않았습니다. 통계·논문을 공공서비스로 대신 표시하지 않습니다.']
    else:
        lines+=['| 서비스·출처ID | API 기관 | API 지원대상 | API 지원내용 | API 수정일 |',
                '|---|---|---|---|---|']
        notes=[]
        for fact in report.service_facts:
            cells=[fact.title+' · '+fact.source_id,*[fact.api_fields.get(key) or '미제공' for key in API_FIELDS]]
            lines.append('| '+' | '.join(text(item) for item in cells)+' |')
            if fact.abbreviated_fields:
                notes+=['발췌 범위 조정: '+text(fact.source_id)+' · '+', '.join(text(item) for item in fact.abbreviated_fields)+
                        ' (길이 제한 또는 본문 링크 대체, 전체 내용은 출처에서 확인)']
        lines+=['',*notes,'','> API 기재값의 발췌이며 실제 지원 여부는 추가 확인이 필요합니다.','',
            '| 출처ID | 장점 해석 — 가설 | 개선 방향 — 제안 | 후속 확인 질문 |','|---|---|---|---|']
        for item in report.service_comparisons:
            lines.append('| '+' | '.join(text(value) for value in
                (item.source_id,item.strength_hypothesis,item.improvement_proposal,item.verification_question))+' |')
    lines+=['','## AS-IS / TO-BE — 현재 가설과 개선 제안','',
        '> AS-IS 문장은 확인된 현황이 아닌 조사할 가설입니다. 위 API 필드와 구분하세요.','',
        '| AS-IS — 가설 | TO-BE — 제안 | 확인 방법 | 참고 출처ID |','|---|---|---|---|']
    for item in report.transitions:
        lines.append('| '+' | '.join(text(value) for value in
            (item.asis_hypothesis,item.tobe_proposal,item.verification_method,', '.join(item.source_ids)))+' |')
    return lines
