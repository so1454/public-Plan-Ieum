"""프로젝트·계획 API 및 조건 검사·재계획을 포함한 LangGraph 연결."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response, Query
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import plans, projects, logs, workspace, exports, selection, personas
from .agent.runtime import execute_chat
from .agent import memory
from .agent.persona import PersonaError
from .agent.llm import ModelError
from .agent.events import EventBus
from .agent.logging_agent import LoggingAgent
from .db import init_db
from .schemas import ChatIn, ChatOut, PlanIn, PlanOut, PlanPatch, PlanSaveResponse, ProjectIn, ProjectOut
from .schemas import RunOut, RunDetailOut, IdeaSelectionIn, PersonaGenerateIn, PersonaSelectIn


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="기획이음 API", lifespan=lifespan)
FRONTEND = Path(__file__).resolve().parents[1] / 'frontend'


class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path,scope)
        # Windows 레지스트리의 .js MIME 설정이 text/plain이어도 모듈을 실행할 수 있어야 한다.
        types = {'.js':'text/javascript; charset=utf-8','.mjs':'text/javascript; charset=utf-8',
                 '.css':'text/css; charset=utf-8'}
        media_type = types.get(Path(path).suffix.lower())
        if media_type and response.status_code in {200,304}:
            response.headers['Content-Type'] = media_type
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Cache-Control'] = 'no-cache'
        return response


app.mount('/static',FrontendFiles(directory=FRONTEND,check_dir=False),name='static')


@app.exception_handler(RequestValidationError)
async def safe_validation_error(request, error):
    # 입력 문서 전체(인증정보가 섞일 수 있음)를 오류 응답에 되돌려주지 않는다.
    return JSONResponse(status_code=422,content={'detail':[
        {'type':item['type'],'loc':list(item['loc']),'msg':item['msg']} for item in error.errors()]})


@app.get('/',include_in_schema=False)
def home():
    return FileResponse(FRONTEND/'index.html',headers={
        'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'self'; frame-ancestors 'none'",
        'X-Content-Type-Options':'nosniff', 'Cache-Control':'no-cache'})


def create_event_bus():
    bus = EventBus()
    bus.subscribe(LoggingAgent().consume)
    return bus


@app.post("/projects", response_model=ProjectOut, status_code=201, tags=["프로젝트"])
def create_project(project: ProjectIn):
    return projects.create_project(project)


@app.get("/projects", response_model=list[ProjectOut], tags=["프로젝트"])
def list_projects():
    return projects.list_projects()


@app.get("/projects/{project_id}", response_model=ProjectOut, tags=["프로젝트"])
def get_project(project_id: str):
    project = projects.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")
    return project


@app.get('/projects/{project_id}/workspace',tags=['프로젝트'])
def get_workspace(project_id: str, session_id: str | None = None):
    project = projects.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404,detail='프로젝트를 찾을 수 없습니다.')
    if session_id is not None and session_id != project['session_id']:
        raise HTTPException(status_code=409,detail='이 프로젝트의 세션 ID가 아닙니다.')
    try:
        return workspace.snapshot(project)
    except (memory.MemoryConflict,ValidationError):
        raise HTTPException(status_code=409,detail='저장된 대화 또는 자료 조건을 확인하세요.') from None


def persona_action(project_id,request,generate=False):
    project=projects.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404,detail='프로젝트를 찾을 수 없습니다.')
    if request.session_id!=project['session_id']:
        raise HTTPException(status_code=409,detail='이 프로젝트의 세션 ID가 아닙니다.')
    try:
        return personas.execute(project,request,create_event_bus(),generate=generate)
    except (PersonaError,ModelError) as error:
        raise HTTPException(status_code=502 if isinstance(error,ModelError) else 409,
            detail={'code':error.code,'safe_message':error.safe_message}) from None
    except memory.MemoryConflict as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


@app.post('/projects/{project_id}/personas',tags=['페르소나'])
def generate_personas(project_id: str,request: PersonaGenerateIn):
    return persona_action(project_id,request,generate=True)


@app.post('/projects/{project_id}/persona-selection',tags=['페르소나'])
def select_persona(project_id: str,request: PersonaSelectIn):
    return persona_action(project_id,request)


@app.post('/projects/{project_id}/idea-selection',tags=['프로젝트'])
def select_idea(project_id: str, request: IdeaSelectionIn):
    project = projects.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404,detail='프로젝트를 찾을 수 없습니다.')
    if request.session_id != project['session_id']:
        raise HTTPException(status_code=409,detail='이 프로젝트의 세션 ID가 아닙니다.')
    try:
        return selection.confirm(project,request,create_event_bus())
    except selection.SelectionError as error:
        raise HTTPException(status_code=409,detail={'code':error.code,'safe_message':error.safe_message}) from None
    except memory.MemoryConflict as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


@app.post("/plans", response_model=PlanSaveResponse, status_code=201, tags=["계획"])
def create_plan(plan: PlanIn):
    try:
        return plans.create_plan(plan)
    except plans.ProjectNotFound:
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.") from None


@app.get("/plans", response_model=list[PlanOut], tags=["계획"])
def list_plans(project_id: str | None = None):
    return plans.list_plans(project_id)


@app.get("/plans/{plan_id}", response_model=PlanOut, tags=["계획"])
def get_plan(plan_id: str):
    plan = plans.get_plan(plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="계획을 찾을 수 없습니다.")
    return plan


@app.patch("/plans/{plan_id}", response_model=PlanSaveResponse, tags=["계획"])
def update_plan(plan_id: str, changes: PlanPatch):
    try:
        return plans.update_plan(plan_id, changes)
    except plans.PlanNotFound:
        raise HTTPException(status_code=404, detail="계획을 찾을 수 없습니다.") from None
    except ValidationError as error:
        # 부분 입력 자체는 맞아도 기존 데이터와 합치면 일정이 잘못될 수 있다.
        errors = error.errors(include_url=False, include_context=False, include_input=False)
        for item in errors:
            item["loc"] = ("body", *item["loc"])
        raise RequestValidationError(errors) from None


def export_plan(plan_id, kind):
    plan=plans.get_plan(plan_id)
    if plan is None:
        raise HTTPException(status_code=404,detail='계획을 찾을 수 없습니다.')
    try:
        content=exports.markdown(plan) if kind=='md' else exports.csv_bytes(plan)
    except exports.ExportError as error:
        raise HTTPException(status_code=409,detail=error.safe_message) from None
    return Response(content=content,media_type='text/markdown' if kind=='md' else 'text/csv',headers={
        'Content-Disposition':f'attachment; filename="gihoek-{plan["plan_id"]}.{kind}"',
        'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


@app.get('/plans/{plan_id}/export/markdown',tags=['계획 내보내기'],response_class=Response)
def download_markdown(plan_id: str):
    return export_plan(plan_id,'md')


@app.get('/plans/{plan_id}/export/csv',tags=['계획 내보내기'],response_class=Response)
def download_csv(plan_id: str):
    return export_plan(plan_id,'csv')


@app.delete("/plans/{plan_id}", status_code=204, response_class=Response, tags=["계획"])
def delete_plan(plan_id: str):
    if not plans.delete_plan(plan_id):
        raise HTTPException(status_code=404, detail="계획을 찾을 수 없습니다.")
    return Response(status_code=204)


@app.post("/chat", response_model=ChatOut, tags=["AI 기본 연결"])
def chat(request: ChatIn):
    project = projects.get_project(request.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")
    if request.session_id is not None and request.session_id != project["session_id"]:
        raise HTTPException(status_code=409, detail="이 프로젝트의 세션 ID가 아닙니다.")
    constraints = request.constraints.model_dump(mode="json", exclude_unset=True) if request.constraints is not None else None
    try:
        previous, token = memory.load(project['project_id'], project['session_id'])
        result = execute_chat(request.message, project, constraints, previous, create_event_bus(),
                              intent=request.intent, schedule_request=request.schedule,auto_conditions=request.auto_conditions)
        saved = memory.save(project['project_id'], project['session_id'], token, previous, request.message, result)
    except memory.MemoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    result['memory']['saved'] = saved
    return result


@app.get('/logs', response_model=list[RunOut], tags=['실행 로그'])
def list_logs(project_id: str | None = None, session_id: str | None = None,
              limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    return logs.list_runs(project_id, session_id, limit, offset)


@app.get('/logs/{run_id}', response_model=RunDetailOut, tags=['실행 로그'])
def get_log(run_id: str):
    result = logs.get_run(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail='실행 로그를 찾을 수 없습니다.')
    return result


@app.delete('/logs/{run_id}', status_code=204, response_class=Response, tags=['실행 로그'])
def delete_log(run_id: str):
    if not logs.delete_run(run_id):
        raise HTTPException(status_code=404, detail='실행 로그를 찾을 수 없습니다.')
    return Response(status_code=204)
