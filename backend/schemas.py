"""화면이 보내는 입력과 서버가 돌려주는 응답의 형식."""
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator
from .agent.persona import PersonaEdits


class ProjectIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=1, max_length=120)
    issue: str = Field(min_length=1, max_length=3000)
    # 세부 조건 스키마는 폼과 Agent를 연결할 때 정의한다.
    conditions: dict[str, Any] = Field(default_factory=dict)


class ProjectOut(ProjectIn):
    project_id: str
    session_id: str
    created_at: datetime
    updated_at: datetime


class ScheduleRange(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    start_at: AwareDatetime
    end_at: AwareDatetime

    @field_validator("start_at", "end_at")
    @classmethod
    def to_kst(cls, value: datetime) -> datetime:
        return value.astimezone(timezone(timedelta(hours=9)))

    @model_validator(mode="after")
    def check_order(self):
        if self.start_at >= self.end_at:
            raise ValueError("시작 시각은 종료 시각보다 빨라야 합니다.")
        return self


class WBSTask(ScheduleRange):
    task_id: str = Field(min_length=1, max_length=80)
    phase: str = Field(default="사전기획", min_length=1, max_length=120)
    task_name: str = Field(min_length=1, max_length=200)
    estimated_minutes: int = Field(gt=0)
    dependency: list[str] = Field(default_factory=list)
    deliverable: str = ""
    status: Literal["예정", "진행", "완료"] = "예정"


class PlanIn(ScheduleRange):
    project_id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=200)
    document: dict[str, Any] = Field(default_factory=dict)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    wbs: list[WBSTask] = Field(min_length=1)

    @model_validator(mode="after")
    def check_wbs(self):
        # 화면에서 직접 고친 문서도 서버에서 검사한다.
        edited = self.document.get('edited_markdown')
        if edited is not None:
            import os
            import re
            if not isinstance(edited,str) or not edited.strip() or len(edited)>100000:
                raise ValueError('직접 수정한 문서는 1~100,000자로 입력하세요.')
            if any(os.getenv(key,'').strip() and os.getenv(key,'').strip() in edited
                   for key in ('GMS_API_KEY','GOV24_API_KEY','KOSIS_API_KEY','KCI_API_KEY')):
                raise ValueError('문서에 인증정보가 포함되어 저장할 수 없습니다.')
            known = {item['source_url'] for item in self.sources if isinstance(item.get('source_url'),str)}
            urls = re.findall(r'https?://[^\s<>\]\)"\']+',edited)
            if any(url.rstrip('.,;') not in known for url in urls):
                raise ValueError('문서의 링크는 조회된 출처와 연결되어야 합니다. 자료를 먼저 확인하세요.')
        ids = [task.task_id for task in self.wbs]
        if len(ids) != len(set(ids)):
            raise ValueError("한 계획 안의 WBS 작업 ID는 서로 달라야 합니다.")
        by_id = {task.task_id:task for task in self.wbs}
        for task in self.wbs:
            if task.start_at < self.start_at or task.end_at > self.end_at:
                raise ValueError("WBS 작업은 계획의 시작·종료 범위 안에 있어야 합니다.")
            for dependency in task.dependency:
                if dependency not in by_id or dependency == task.task_id:
                    raise ValueError('선행 작업은 같은 계획의 다른 WBS 작업이어야 합니다.')
                if by_id[dependency].end_at > task.start_at:
                    raise ValueError('선행 작업이 끝난 뒤에 다음 작업을 시작해야 합니다.')
        return self


class PlanOut(PlanIn):
    plan_id: str
    created_at: datetime
    updated_at: datetime


class PlanPatch(BaseModel):
    """보낸 항목만 수정한다. 생략과 null은 다르게 처리한다."""
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    document: dict[str, Any] | None = None
    sources: list[dict[str, Any]] | None = None
    wbs: list[WBSTask] | None = Field(default=None, min_length=1)
    start_at: AwareDatetime | None = None
    end_at: AwareDatetime | None = None

    @model_validator(mode="before")
    @classmethod
    def require_changes(cls, value):
        if isinstance(value, dict):
            if not value:
                raise ValueError("수정할 항목을 하나 이상 보내세요.")
            if any(item is None for item in value.values()):
                raise ValueError("수정 항목에 null을 보낼 수 없습니다. 유지할 항목은 생략하세요.")
        return value


class OverlapWarning(BaseModel):
    task_id: str
    conflicting_plan_id: str
    conflicting_task_id: str
    conflict_type: Literal["same_plan", "saved_plan"]
    message: str


class PlanSaveResponse(BaseModel):
    plan: PlanOut
    overlap_warnings: list[OverlapWarning]


class MinimumCounts(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    statistics: int = Field(default=0, ge=0, le=10)
    public_services: int = Field(default=0, ge=0, le=10)
    research: int = Field(default=0, ge=0, le=10)


class SearchConstraints(BaseModel):
    """현재 코드가 판정할 수 있는 명시적 조건. 의미적 관련성 판정과 구분한다."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    minimum_counts: MinimumCounts = Field(default_factory=MinimumCounts)
    date_from: str | None = None
    date_to: str | None = None
    required_terms: list[str] = Field(default_factory=list, max_length=10)
    fixed_queries: dict[str, str] = Field(default_factory=dict)
    require_research_detail: bool = False

    @field_validator("date_from", "date_to")
    @classmethod
    def check_date(cls, value):
        if value is not None:
            from datetime import date
            import re
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                raise ValueError("기간은 YYYY-MM-DD 형식이어야 합니다.")
            date.fromisoformat(value)
        return value

    @field_validator("required_terms")
    @classmethod
    def check_terms(cls, values):
        if any(not value.strip() or len(value) > 80 for value in values):
            raise ValueError("필수 단어는 공백이 아닌 1~80자여야 합니다.")
        return list(dict.fromkeys(value.strip() for value in values))

    @field_validator("fixed_queries")
    @classmethod
    def check_queries(cls, values):
        if set(values) - {"statistics", "public_services", "research"}:
            raise ValueError("고정 검색어의 자료 유형을 확인하세요.")
        if any(not value.strip() or len(value) > 200 for value in values.values()):
            raise ValueError("고정 검색어는 공백이 아닌 1~200자여야 합니다.")
        return {key:value.strip() for key,value in values.items()}

    @model_validator(mode="after")
    def check_dates(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("기간 시작일은 종료일보다 늦을 수 없습니다.")
        return self


class AvailabilitySlot(ScheduleRange):
    @model_validator(mode='after')
    def check_slot(self):
        if self.start_at.date() != self.end_at.date():
            raise ValueError('가용 시간대는 KST 기준 같은 날짜 안에서 입력하세요.')
        if any(value.second or value.microsecond for value in (self.start_at,self.end_at)):
            raise ValueError('가용 시간대는 분 단위로 입력하세요.')
        return self


class TaskEstimate(BaseModel):
    model_config = ConfigDict(extra='forbid',str_strip_whitespace=True)
    task_id: str = Field(pattern=r'^[A-Za-z][A-Za-z0-9_-]{0,39}$')
    phase: str = Field(default='사전기획',min_length=1,max_length=120)
    task_name: str = Field(min_length=1,max_length=160)
    estimated_minutes: StrictInt = Field(ge=1,le=480)
    dependency: list[str] = Field(default_factory=list,max_length=20)
    deliverable: str = Field(default='',max_length=250)


def order_estimates(tasks):
    ids = [task.task_id for task in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError('작업 ID는 중복될 수 없습니다.')
    known = set(ids)
    if any(set(task.dependency)-known or task.task_id in task.dependency for task in tasks):
        raise ValueError('선행 작업은 존재하는 다른 작업 ID여야 합니다.')
    pending, ordered, done = list(tasks), [], set()
    while pending:
        task = next((task for task in pending if set(task.dependency).issubset(done)),None)
        if task is None:
            raise ValueError('작업의 선후관계에 순환이 있습니다.')
        ordered.append(task)
        done.add(task.task_id)
        pending.remove(task)
    return ordered


class ScheduleIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    available_slots: list[AvailabilitySlot] = Field(min_length=1,max_length=62)
    daily_limit_minutes: StrictInt = Field(default=180,ge=1,le=1440)
    tasks: list[TaskEstimate] | None = Field(default=None,min_length=1,max_length=20)

    @model_validator(mode='after')
    def check_availability(self):
        slots = sorted(self.available_slots,key=lambda slot:slot.start_at)
        daily = {}
        for index, slot in enumerate(slots):
            if index and slot.start_at < slots[index-1].end_at:
                raise ValueError('가용 시간대끼리는 겹칠 수 없습니다.')
            day = slot.start_at.date()
            daily[day] = daily.get(day,0)+int((slot.end_at-slot.start_at).total_seconds()/60)
        if any(minutes > self.daily_limit_minutes for minutes in daily.values()):
            raise ValueError('일별 가용 시간 합계가 daily_limit_minutes를 초과합니다.')
        if self.tasks is not None:
            order_estimates(self.tasks)
        return self


class PersonaGenerateIn(BaseModel):
    model_config = ConfigDict(extra='forbid',str_strip_whitespace=True)
    session_id: str = Field(min_length=1)
    expected_generation_id: str | None = Field(default=None,min_length=1,max_length=80)


class PersonaSelectIn(BaseModel):
    model_config = ConfigDict(extra='forbid',str_strip_whitespace=True)
    session_id: str = Field(min_length=1)
    generation_id: str = Field(min_length=1,max_length=80)
    selected_persona_id: Literal['P01','P02','P03']
    reason: str = Field(min_length=1,max_length=250)
    edits: PersonaEdits | None = None


class IdeaSelectionIn(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    session_id: str = Field(min_length=1)
    draft_run_id: str = Field(min_length=1)
    selected_idea_id: Literal['I01','I02','I03']
    reason: str = Field(min_length=1,max_length=250)


class ChatIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    project_id: str = Field(min_length=1)
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, min_length=1)
    constraints: SearchConstraints | None = None
    intent: Literal['chat','draft','schedule'] = 'chat'
    schedule: ScheduleIn | None = None
    auto_conditions: bool = False

    @model_validator(mode='after')
    def require_schedule(self):
        if self.intent == 'schedule' and self.schedule is None:
            raise ValueError('일정 요청에는 schedule.available_slots가 필요합니다.')
        if self.intent != 'schedule' and self.schedule is not None:
            raise ValueError('schedule은 intent=schedule일 때만 입력하세요.')
        if self.auto_conditions and self.intent != 'chat':
            raise ValueError('자동 조건 해석은 일반 대화 요청에서만 사용하세요.')
        return self


class ChatOut(BaseModel):
    run_id: str
    project_id: str
    session_id: str
    status: Literal["completed", "partial", "failed", "limit_reached"]
    response: str
    sources: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    trace: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    checks: dict[str, Any] = Field(default_factory=dict)
    constraints: dict[str, Any] = Field(default_factory=dict)
    replan_count: int = 0
    execution_budget: dict[str, Any] = Field(default_factory=dict)
    memory: dict[str, Any] = Field(default_factory=dict)
    logging: dict[str, Any] = Field(default_factory=dict)
    draft: dict[str, Any] | None = None
    schedule: dict[str, Any] | None = None
    request_analysis: dict[str, Any] = Field(default_factory=dict)


class RunOut(BaseModel):
    run_id: str
    project_id: str
    session_id: str
    status: Literal['running','completed','partial','failed','limit_reached']
    created_at: str
    finished_at: str | None
    elapsed_ms: int | None
    event_count: int


class ExecutionEventOut(BaseModel):
    event_id: str
    project_id: str
    session_id: str
    run_id: str
    seq: int
    event_type: str
    stage: str
    timestamp: str
    status: str
    tool_name: str | None
    input_summary: Any
    output_summary: Any
    decision_reason: str | None
    error_code: str | None
    replan_index: int
    elapsed_ms: int


class RunDetailOut(RunOut):
    events: list[ExecutionEventOut]
    problems: list[dict[str, Any]]
    complete: bool
