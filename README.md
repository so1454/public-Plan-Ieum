<p align="center">
  <img src="frontend/assets/logo-horizontal-navy.svg" width="250" alt="기획이음 로고">
</p>

<h1 align="center">기획이음</h1>
<p align="center"><strong>공공정보의 근거를 잇고, 아이디어를 기획 문서와 작업 일정으로 연결합니다.</strong></p>

<p align="center">
  <img src="docs/images/badge-python.svg" alt="Python 3.12">
  <img src="docs/images/badge-fastapi.svg" alt="FastAPI">
  <img src="docs/images/badge-langgraph.svg" alt="LangGraph">
  <img src="docs/images/badge-gms.svg" alt="GMS gpt-5-nano">
  <img src="docs/images/badge-sqlite.svg" alt="SQLite">
  <img src="docs/images/badge-javascript.svg" alt="JavaScript ES modules">
</p>

![기획이음 — 실제 API 자료를 활용하는 기획 대화](docs/screenshots/01-home.png)

## 1. 프로젝트 소개

기획이음은 **공공서비스 아이디어를 처음 구체화하는 기획자·교육생을 위한 Agent 기반 사전기획 플래너**입니다. 정부24의 기존 서비스, KOSIS의 통계표 후보, KCI의 논문 메타데이터를 조사하고, 선택한 대상과 아이디어를 기획 문서·작업 일정으로 연결합니다.

Movie Planner의 실행 구조를 공공서비스 기획 도메인으로 확장했습니다. 단순한 추천 답변에 그치지 않고 **어떤 자료를 조회했고, 어떤 조건이 부족하며, 왜 실행이 종료됐는지 확인할 수 있는 구조**를 목표로 삼았습니다.

**이 프로젝트에서 보여주려는 역량**

- 문제와 사용자 동선을 정의하고 필수·확장 기능의 우선순위를 정하는 서비스 기획
- 모델의 판단과 코드의 검증·계산을 분리하는 Agent·API·데이터 설계
- 외부 API의 서로 다른 응답을 공통 Tool 계약으로 연결하는 백엔드 구현
- 실행 로그와 실제 결과를 대조하여 실패를 진단하고 검증 근거를 남기는 개발 방식

## 2. 프로젝트 개요

| 항목 | 내용 |
|---|---|
| 프로젝트 유형 | SSAFY AI 코어 프로젝트 3회차 · 개인 학습 프로젝트 |
| 기간 | 과제는 3일 편성. 저장된 개발·검증 문서에서 확인되는 기록은 2026.11.19~11.20이며, 전체 착수일은 별도 미확인 |
| 인원 | 사용자 1명의 기획·학습 진행, AI 코딩 도구와 구현·검증 협업 |
| 개발 형태 | FastAPI 백엔드 + 빌드 없는 HTML/CSS/JavaScript 프론트엔드 |
| 모델·데이터 | SSAFY GMS · 정부24 · KOSIS · KCI |
| 시연 주소 | [로컬 서비스](http://127.0.0.1:8000/) · [Swagger API](http://127.0.0.1:8000/docs) |
| 공개 배포 URL | 확인된 공개 주소 없음. 위 주소는 실행한 컴퓨터에서만 사용하는 로컬 주소 |
| 주요 산출물 | 실행 앱, Tool·Agent·API 소스, 기획 문서·WBS, 검증 기록, 제출용 README |
| 상세 문서 | [기존 제출용 README](README.md) · [검증 근거](docs/submission_verification.json) |

공개 사용자 수·운영 기간·실서비스 이용 효과는 측정하지 않았습니다. 아래 성과는 구현물과 확인한 시험 결과를 기준으로 작성했습니다.

## 3. 기획 배경 및 목적 — Problem & Solution

### Problem: 자료를 찾는 일과 기획을 완성하는 일이 분리된다

공공서비스를 기획하려면 기존 지원사업, 사회문제 관련 통계, 선행 연구를 서로 다른 사이트에서 찾아야 합니다. 자료를 모은 뒤에도 대상·아이디어·요구사항·일정을 별도로 정리해야 하며, 검색 결과만으로 무엇이 사실이고 무엇이 가설인지 판단하기 어렵습니다.

프로젝트에서는 이를 실제 사용자 조사로 입증한 문제라고 단정하지 않고 **검증할 기획 가설**로 두었습니다.

| 문제 가설 | 해결 방향 | 구현으로 연결한 선택 |
|---|---|---|
| 자료 출처가 분산되어 탐색 흐름이 끊긴다 | 한 대화에서 필요한 자료 유형을 조사 | 서로 다른 3개 API를 4개 Tool로 연결 |
| 조건을 많이 입력해야 시작할 수 있다 | 추천 대상·조사 깊이·기간을 선택하며 구체화 | 페르소나 3종, 대화 안 선택지, 기간 달력 |
| 검색 결과와 AI의 해석이 섞인다 | 확인된 API 필드와 가설·제안을 분리 | 실제 출처 ID 검사, 서비스 API 발췌와 제안 별도 저장 |
| 문서를 만든 뒤 실행 순서를 다시 정해야 한다 | 문서에서 작업 시간·일정으로 이어가기 | 가용 슬롯·선행 작업·예상 분을 검사하는 WBS |
| 잘못된 결과의 원인을 찾기 어렵다 | 결과뿐 아니라 과정도 관측 가능하게 만들기 | 단계별 이벤트·독립 로깅·진단 화면 |

### 도메인 적합성

과제 조건인 **외부 API 3종 이상 / 판단이 필요한 요청 / 저장·관리할 결과물**을 각각 공공서비스·통계·논문 조사, 자료 조건·가용 시간 판단, 기획 문서와 일정 CRUD로 연결했습니다.

예를 들어 “통계 2개와 논문 2개를 확보해 달라”는 요청은 유형별 고유 개수를 검사합니다. “330분 작업을 하루 150분씩 이틀에 배치해 달라”는 요청은 가용 300분과 비교해 30분 부족을 알립니다. 없는 자료나 시간을 만들어 조건을 충족시키지 않습니다.

## 4. 주요 기능 및 서비스 화면

### 4.1 채팅에서 시작해 선택으로 이어지는 기획

문제 하나를 입력하면 대상 가설을 구체화하고, 도우미 답변 안에서 다음 행동을 선택합니다. 조사 깊이·기간·아이디어를 고를 때마다 독립된 폼을 찾아 이동하는 부담을 줄이는 방향입니다.

현재 화면의 [실제 기획 대화 이미지](docs/screenshots/03-document.png)에서는 정부24·KOSIS·KCI에 필요한 검색어를 전달한 사용자 요청과 실제 조회 응답을 확인할 수 있습니다. 대표 이미지의 프로젝트는 교육용 예시인 **아이돌봄 정보 연결**입니다.

| 주요 화면 | 주요 화면 |
|---|---|
| ![첫 화면의 중앙 입력·프로젝트 카드](docs/screenshots/01-home.png)<br>**① 첫 화면의 중앙 입력·프로젝트 카드**<br>새로운 문제를 바로 입력해 시작하거나 기존 기획을 이어가기 | ![실제 API로 만든 예시 프로젝트 3개](docs/screenshots/02-projects.png)<br>**② 예시 프로젝트 카드와 작업 진입**<br>검증된 예시 프로젝트 3종에서 '이어서 기획하기'로 흐름 탐색 |
| ![실제 API 자료의 제목·시점·출처·조회 한계](docs/screenshots/07-sources.png)<br>**③ 근거 자료 카드와 조회 한계 표시**<br>정부24·KOSIS·KCI 실제 출처와 조회 한계를 구분해 객관적 검토 | ![기획 문서와 아이디어 검토](docs/screenshots/03-document.png)<br>**④ 기획 문서 초안과 아이디어 3종 비교**<br>근거 기반 11항목 기획 초안을 검토하고 핵심 아이디어 선택 |
| ![날짜와 시간이 포함된 저장 일정](docs/screenshots/04-saved-plan.png)<br>**⑤ 기획하기 / 보관함 메뉴와 저장 일정**<br>생성·검토와 저장 관리를 구분하고 점심 공백을 제외한 WBS 확인 | ![실행 기록과 단계별 이벤트](docs/screenshots/05-logs.png)<br>**⑥ 실행 기록과 단계별 이벤트 추적**<br>Agent의 분석·Tool 호출·조건 검사·재계획 과정을 투명하게 진단 |
| ![가운데 프로젝트 선택 모달](docs/screenshots/06-project-picker.png)<br>**⑦ 가운데 프로젝트 선택 모달**<br>프로젝트를 고르고 확정한 뒤 대화·문서·자료를 함께 전환 | |


브랜드는 Deep Teal `#176B6B`, Ink Navy `#142E4B`, Lime `#D4EF78`를 중심으로 구성하며, 원본 SVG 로고·파비콘과 CSS 변수를 사용합니다.

### 4.2 외부 API 자료 조사와 조건 판단

| Tool | 실제로 확인하는 정보 | 확인하지 않는 정보 |
|---|---|---|
| `search_public_services` | 정부24의 서비스명·기관·지원대상·지원내용·출처 | 개인 자격·현재 신청 가능·전국 전체 서비스 검색 |
| `search_statistics` | KOSIS 통계표 제목·기관·ID·수록기간·출처 | 통계 수치·증감률·인과관계 |
| `search_research` | KCI 논문 후보 제목·ID·발행시점·출처 | 연구 결론·논문 품질 |
| `get_research_detail` | 검색 결과의 실제 논문 ID로 상세 메타데이터·초록 존재 여부 | 원문·초록 전문 |

각 결과는 공통 `ok / data / error / meta` 형식으로 정규화합니다. 모델은 명세를 보고 필요한 Tool을 고르고, 코드가 입력·출처·날짜·필수 단어·유효 개수를 검사합니다. 정부24는 기본 3페이지, 최대 5페이지를 100건씩 확인한 뒤 검색 단어를 비교하는 **제한 범위 탐색**입니다.

자료가 부족하면 재계획하고, 인증 오류처럼 재시도해도 해결되지 않는 실패는 설정 확인으로 안내합니다. 자료 유형을 서로 대신 세거나 미확인 조건을 충족으로 바꾸지 않습니다.

### 4.3 기획 문서와 선택의 일관성

선택한 페르소나와 실제 자료를 바탕으로 아이디어 3개를 비교하고 하나를 확정합니다. 교육용 기획 문서는 다음 11개 항목으로 구성됩니다.

> 사업 개요 → 배경·필요성 가설 → 대상·페르소나 → 조사자료 분석 → 기존 서비스 비교 → 아이디어 비교·선택 → AS-IS/TO-BE → FR/NFR → WBS → 기대효과·후속 확인 → 출처

정부24에서 받은 사실 필드는 코드가 붙이고, 모델의 장점 해석·개선 방향·기대효과는 가설 또는 제안으로 구분합니다. 문서에 없는 출처 ID나 잘못된 JSON 구조가 들어오면 반영을 거부합니다. 대상이나 아이디어가 바뀌면 이전 초안을 다시 검토하도록 연결합니다.

이 문서는 공식 NIA 서식의 적합성이 인증된 완성본이 아닙니다. 문장 사실성과 자료의 의미적 적합성은 추가 검토가 필요합니다.

### 4.4 점심시간을 비우는 사전기획 일정

날짜 범위와 하루 가용 시간을 선택하고 작업별 예상 분을 입력하거나 AI 제안을 받습니다. Python이 선행 관계·시간 선후·하루 한도를 검사하고, 1인 순차 작업을 슬롯에 나눠 배치합니다.

| 실제 예시의 입력 | 확인한 결과 |
|---|---|
| 2026.11.23~11.25, 매일 11:00~12:20 / 13:30~14:40 | 총 가용 450분, 점심 공백 유지 |
| 5개 원 작업, 예상 합계 330분 | 9개 일정 구간으로 분할, 저장 후 합계 일치 |
| 선행 작업 지정 | 선행 작업의 마지막 구간 이후 후속 작업 배치 |
| 가용 시간보다 큰 작업량 | 부족 분과 다음 조정 행동 안내, 저장 가능한 정상 일정과 구분 |

실제 측정한 업무 시간이나 다인 자원 최적화 결과가 아니라 **사전기획을 위한 추정 일정**입니다.

### 4.5 저장·수정·내보내기와 실행 진단

계획은 문서·출처·WBS와 함께 CRUD를 제공합니다. 시간 겹침은 사용자 판단을 위해 경고하고 저장하므로 새 계획을 만들었다고 이전 안이 자동 삭제되지 않습니다.

저장본은 Markdown·CSV로 내려받습니다. CSV에는 UTF-8 BOM과 수식 해석 방지를 적용했습니다. 실행 기록에서는 요청 분석·Tool 호출·조건 판단·재계획·응답 중 어느 단계에서 문제가 생겼는지 확인합니다.

**화면 기록 상태:** 기획 대화 1장 신규 촬영 완료. 첫 화면·프로젝트 목록·기획 문서·저장 일정·실행 로그·프로젝트 모달·자료 카드의 별도 신규 촬영은 미완료입니다. 이 문서에는 이전 화면을 최신 캡처로 표시하지 않았습니다.

## 5. 기술 스택 및 선정 이유

아래 이유는 실제 구현 구조와 학습 맥락을 기준으로 정리한 선택의 적합성입니다.

| 기술 | 선택 이유 | 감수한 범위·절충 |
|---|---|---|
| Python + FastAPI | 수업에서 배운 요청·응답·CRUD를 확장하고, API 계약과 Swagger 검증을 연결 | 로컬 단일 사용자 실행 중심 |
| Pydantic | Tool 입력·AI 문서·시간/선행 조건을 명시적으로 검사 | 모델이 형식을 지키지 못하면 부분 실패로 처리해야 함 |
| LangGraph | 실행 상태와 조건 분기·재계획·상한을 코드에서 드러내기 | 프레임워크 사용 자체가 좋은 검색 전략을 보장하지 않음 |
| GMS | 제공된 모델 환경에서 Tool 선택과 문장 생성 구현 | 모델 이용량·통신·생성 한도에 의존 |
| SQLite | 별도 DB 서버 없이 프로젝트·계획·로그·Memory 재현 | 다중 사용자·대규모 동시 쓰기 운영 검증은 별도 필요 |
| HTML/CSS/JavaScript ES modules | 별도 프론트 빌드 없이 같은 출처 API와 빠르게 통합 | 복잡한 상태·화면 규모가 커지면 구조 개선 검토 필요 |
| unittest + Node test runner | API·Tool·계산·표시 로직을 대역과 격리 DB로 반복 확인 | 실제 API·브라우저 검증을 대체하지 않음 |

고정 의존성은 [requirements.txt](requirements.txt), 실제 설정 예시는 [.env.example](.env.example)에 있습니다.

## 6. 시스템 아키텍처

```mermaid
flowchart LR
    User[사용자] --> UI[채팅·선택·보관함]
    UI --> API[FastAPI]
    API --> Main[Main Agent / LangGraph]
    Main <--> Model[GMS / Tool 선택·문장 생성]
    Main --> Registry[Tool Registry]
    Registry <--> Providers[정부24 · KOSIS · KCI]
    Main --> Rules[조건 검사·시간 계산]
    Rules --> Main
    Main --> Bus[EventBus]
    Bus --> Logger[Logging Agent]
    Logger --> Logs[(실행·이벤트 저장)]
    API <--> Store[(프로젝트·Memory·계획)]
```

### 핵심 설계: 모델의 판단과 코드의 책임 분리

- **모델:** 요청에 필요한 자료·Tool·입력을 선택하고 가설·기획 문장을 생성합니다.
- **Python:** HTTP 통신, 입력·출처·조건 검증, 일정 계산, 저장을 수행합니다.
- **Main Agent:** 분석 → 계획 → 호출 → 판단 → 필요 시 재계획 → 응답의 실행 상태를 관리합니다. 단계의 뼈대와 달리 Tool 종류·순서는 요청별로 달라집니다.
- **Logging Agent:** Main Agent가 발행한 이벤트를 구독해 기록합니다. Main·Tool·LLM을 직접 호출하지 않습니다.

현재 Logging Agent는 같은 프로세스의 구독 모듈입니다. 별도 LLM Agent나 분산 메시지 시스템으로 설명하지 않습니다. 로그를 평가해 다음 계획을 고치는 심화 피드백 루프도 미구현입니다.

### 유한한 실행과 분리된 맥락

재계획 최대 2회, 요청 전체 모델 호출 최대 14회, 논리 Tool 요청 최대 20회, 실행 예산 120초를 적용합니다. 일시적 Tool 실패의 입력별 재시도 1회는 재계획과 별도이며 동일 입력은 요청 안에서 캐시합니다.

Memory는 프로젝트·세션별 최근 6턴·자료 최대 40개·약 160,000바이트 상한으로 관리하고 CAS로 동시 갱신 덮어쓰기를 막습니다. Memory는 다음 대화의 맥락이고, 실행 로그는 진단 근거입니다.

## 7. 서비스 설계

### 사용자 흐름

```mermaid
flowchart TD
    Start[문제 입력 또는 기존 프로젝트] --> Target[대상 가설 선택·수정]
    Target --> Search[자료 조건 선택·실제 조사]
    Search --> Check{조건 충족 여부}
    Check -->|부족·상한 남음| Replan[조건을 유지하고 재계획]
    Replan --> Search
    Check -->|부분·실패·상한| Guide[부족 이유와 다음 행동 안내]
    Check -->|명시 조건 통과| Draft[기획 초안·아이디어 비교]
    Draft --> Choice[아이디어 선택·문서 검토]
    Choice --> Schedule[가용 시간·작업 일정 계산]
    Schedule --> Time{시간 충분 여부}
    Time -->|부족| Adjust[시간 또는 작업 범위 조정]
    Adjust --> Schedule
    Time -->|검토 후 저장| Saved[보관함·수정·내보내기]
```

명시 조건의 통과는 자료의 의미·신청 자격·정책 효과의 입증과 다릅니다. 초안·일정은 제안이며 별도 저장을 거쳐 보관합니다.

### ERD

```mermaid
erDiagram
    PROJECTS ||--o{ PLANS : contains
    PROJECTS ||--o{ RUNS : executes
    RUNS ||--o{ EXECUTION_LOGS : records
    PROJECTS {
        TEXT project_id PK
        TEXT session_id
        TEXT title
        TEXT issue
        TEXT conditions_json
        TEXT memory_json
        TEXT created_at
        TEXT updated_at
    }
    PLANS {
        TEXT plan_id PK
        TEXT project_id FK
        TEXT title
        TEXT document_json
        TEXT sources_json
        TEXT wbs_json
        TEXT start_at
        TEXT end_at
    }
    RUNS {
        TEXT run_id PK
        TEXT project_id FK
        TEXT session_id
        TEXT status
        TEXT created_at
        TEXT finished_at
        INTEGER elapsed_ms
    }
    EXECUTION_LOGS {
        TEXT event_id PK
        TEXT run_id FK
        INTEGER seq
        TEXT event_type
        TEXT stage
        TEXT timestamp
        TEXT payload_json
    }
```

ERD는 핵심 필드를 요약했습니다. 계획의 생성·수정 시각 등 전체 정의는 [db.py](backend/db.py)를 따릅니다. `(run_id, seq)`는 고유하며, 실행 삭제 시 연결 이벤트를 함께 삭제합니다. 출처·WBS·Memory는 현재 별도 정규화 테이블이 아닌 JSON으로 보관합니다.

### API 명세 요약

| 영역 | Method · 경로 | 역할 |
|---|---|---|
| 프로젝트 | `POST /projects`, `GET /projects`, `GET /projects/{id}` | 생성·목록·상세 |
| 작업 복원 | `GET /projects/{id}/workspace` | 대화·자료·조건·초안 복원, 모델 호출 없음 |
| 대상 | `POST /projects/{id}/personas`, `POST /projects/{id}/persona-selection` | 페르소나 생성·선택 |
| 아이디어 | `POST /projects/{id}/idea-selection` | 현재 초안 버전의 선택 확정 |
| Agent | `POST /chat` | `intent=chat/draft/schedule`로 실행 요청 |
| 계획 | `POST /plans`, `GET /plans`, `GET /plans/{id}` | 저장·목록·상세 |
| 계획 관리 | `PATCH /plans/{id}`, `DELETE /plans/{id}` | 직접 수정·삭제 |
| 내보내기 | `GET /plans/{id}/export/markdown`, `GET /plans/{id}/export/csv` | 저장본 파일 생성 |
| 실행 로그 | `GET /logs`, `GET /logs/{run_id}`, `DELETE /logs/{run_id}` | 목록·순서/진단·삭제 |

ID는 응답에서 받은 실제 값을 사용합니다. `/plans?project_id=...`는 프로젝트별 목록이고 `/plans/{plan_id}`는 한 계획의 상세입니다.

계획 저장은 `201 {plan, overlap_warnings}`를 반환합니다. `/chat`의 HTTP 200에서도 `partial`, `failed`, `limit_reached`일 수 있으므로 `status`, `checks`, `errors`, `memory.saved`, `logging.status`를 함께 확인합니다. 공개 프로젝트 삭제 API와 로그 수정 API는 제공하지 않습니다.

### 확장 지점

새 Tool은 입력 모델·공통 결과·실패 조건·제공자를 정의한 뒤 [registry.py](backend/tools/registry.py)에 등록합니다. 모델이 읽는 설명을 함께 바꾸므로 “어떤 상황에 사용하고 무엇을 반환하지 않는가”도 확장 계약에 포함됩니다.

## 8. 프로젝트 디렉터리 구조

```text
one_day_project/
├─ backend/
│  ├─ main.py / schemas.py / config.py / db.py
│  ├─ projects.py / plans.py / workspace.py / logs.py / exports.py
│  ├─ personas.py / selection.py
│  ├─ agent/
│  │  ├─ runtime.py / llm.py / graph.py
│  │  ├─ constraints.py / interpret.py / memory.py
│  │  ├─ events.py / logging_agent.py
│  │  └─ persona.py / draft.py / planning.py / comparison.py / document.py / schedule.py
│  └─ tools/
│     └─ registry.py / common.py / kosis.py / gov24.py / kci.py / __main__.py
├─ frontend/
│  ├─ index.html / app.js
│  ├─ app.css / conversation.css / interface.css
│  ├─ helpers.mjs / conversation.mjs / workflow.mjs
│  ├─ notifications.mjs / icons.mjs / calendar.mjs / ui-state.mjs
│  └─ assets/
├─ tests/                     # 단위·API·연결 검증, 예시 복원
├─ data/demo_seed.json        # 실제 API/GMS로 검증한 예시 스냅샷
├─ docs/                     # 설계·개발·검증 기록
│  ├─ images/                # 이번 포트폴리오용 신규 캡처·배지
│  └─ screenshots/           # 기존 제출용 README 참조 이미지
├─ .env.example / requirements.txt / .gitignore
├─ README.md                 # 기존 제출용 통합 문서
└─ README.portfolio.md       # 별도 포트폴리오 문서
```

핵심 코드: [실행 그래프](backend/agent/graph.py) · [Tool 명세](backend/tools/registry.py) · [조건 평가](backend/agent/constraints.py) · [일정 배치](backend/agent/schedule.py) · [이벤트 발행](backend/agent/events.py) · [구독 기록](backend/agent/logging_agent.py).

## 9. 팀 구성 및 역할

개인 학습 프로젝트로, 서비스 기획과 백엔드 흐름의 설계·검증을 중심으로 진행하고 AI 코딩 도구의 설명·구현 지원을 활용했습니다. 별도의 팀원·디자이너·배포 담당자를 임의로 설정하지 않았습니다.

| 역할 | 직접 참여한 판단·활동 | 연결된 결과 |
|---|---|---|
| 서비스 기획 | 공공서비스 도메인 선정, 문서·일정의 연결, 필수 우선 범위 결정 | 도메인 조건·개발 인계·필수/심화 구분 |
| 설계 검토 | AI 판단/코드 계산·Memory/로그·기본/심화 Agent의 책임을 질문하고 확인 | 실행 단계·상한·구독 이벤트·저장 구조 |
| API·백엔드 검증 | 초기 외부 API 실행, Swagger CRUD, 404/422·ID·겹침 결과 직접 확인 | 실제 호출·저장/조회·오류 진단 기록 |
| UX·브랜드 결정 | 채팅 중심 선택, 입력 최소화, 모달·달력·메뉴 이름·줄바꿈 피드백 | 사용자 동선과 브랜드 기반 화면 |
| 제출·결과 검토 | 실제 예시3개·스크린샷·검증/체크리스트 통합 요구 | 재현 가능한 예시·README |
| AI 도구와 협업 | 코드 작성·수정·자동 검사·문서 정리에 구현 지원 활용 | 소스와 검증 산출물 |

모든 코드를 독립적으로 수기 작성한 것으로 표기하지 않습니다. 프로젝트의 기획 의도와 설계 판단, 직접 확인한 동작을 설명할 수 있는 역량과 AI 협업 범위를 함께 드러내는 방식으로 정리했습니다.

## 10. 협업 및 프로젝트 관리

### 기능 수보다 검증 가능한 흐름을 우선

작업 순서는 환경·실제 API → CRUD → Tool 계약 → Agent 판단·재계획 → Memory·로그 → 문서·일정 → UI 통합 → 실제 검증·제출로 나눴습니다. 고도화보다 필수 동작과 검증 기록을 우선했습니다.

| 관리 방식 | 실제 근거 |
|---|---|
| 요구사항과 구현 대조 | [요구사항 대조표](docs/요구사항_대조표.md), 제출용 README의 추적 ID |
| 다음 작업과 인계 | [이어하기 메모](docs/이어하기_메모.md) |
| 문제·수정·검증 이력 | [개발 검증 기록](docs/개발_검증기록.md) |
| 상태 구분 | 구현과 검증을 구분하고 통과/실패/미확인을 별도 기록 |
| 재현성 | 고정 의존성·설정 예제·격리 DB·검증 스냅샷 복원 |
| UI 피드백 | 실행 결과를 확인한 뒤 사용자 요청에 따라 단계 안내·선택 위치·정렬 보완 |

Git Flow, PR 리뷰, 이슈 트래커, CI/CD를 운영했다는 근거는 확인하지 못했으므로 사용한 협업 방식으로 기재하지 않았습니다. 상호 체크리스트도 실제 수행 전에는 결과를 채우지 않았습니다.

## 11. 트러블 슈팅

### 11.1 화면은 보이지만 메뉴가 전부 동작하지 않았다

**현상:** HTML은 표시되는데 왼쪽 메뉴를 포함한 JavaScript 동작이 실행되지 않았습니다.

**원인:** Windows의 정적 파일 MIME 설정 때문에 `.js`가 `text/plain`으로 응답해 브라우저의 모듈 실행 조건을 충족하지 못했습니다.

**해결:** [FrontendFiles](backend/main.py)에서 JS/MJS/CSS Content-Type을 명시하고 캐시 갱신·nosniff 설정을 적용했습니다. 정적 응답 검사와 이후 브라우저 조작으로 실행을 확인했습니다.

**배운 점:** 클릭 이벤트만 확인하기 전에 브라우저가 스크립트를 실행할 수 있는 HTTP 응답인지 확인해야 합니다. 프론트 결함의 원인이 서버의 정적 파일 제공 방식일 수 있었습니다.

### 11.2 모델이 반환한 JSON을 그대로 저장할 수 없었다

**현상:** 실제 GMS 문서 생성에서 서비스 비교 출처가 맞지 않거나 `planning`에 허용하지 않은 키가 들어가 초안 생성이 부분 실패했습니다.

**판단:** JSON 응답 옵션이 문서 스키마 준수를 보장하지는 않습니다. 형식이 맞더라도 실제 조회한 근거와 연결되는지 별도로 확인해야 합니다.

**해결:** [draft.py](backend/agent/draft.py)의 Pydantic·출처 ID 검사와 [comparison.py](backend/agent/comparison.py)의 실제 API 필드 재계산으로 잘못된 결과 반영을 차단했습니다. 필드 명세를 보강하고 기존 자료를 유지한 채 실제 재요청을 검증했습니다.

**배운 점:** 모델 실패를 숨기기보다 기존 상태를 보존하고 재시도 가능한 실패로 표현하는 것이 중요했습니다. 성공 응답뿐 아니라 `memory.saved`와 로그 완결성도 확인하도록 검증 기준을 보완했습니다.

### 11.3 “다시 검색하기”가 항상 회복으로 이어지지는 않았다

**현상:** 실제 모델의 재계획 실험에서 필요한 통계2건을 확보하지 못하고 재계획2회 뒤 `limit_reached`로 종료했습니다. 같은 라운드 안의 검색어 변경으로 회복한 다른 실험과 결과가 달랐습니다.

**해결:** 성공으로 합쳐 기록하지 않고 재계획 횟수·Tool 실행·고유 자료 개수·오류를 구분했습니다. 동일 입력 캐시와 실행 예산으로 무한 반복을 차단했습니다.

**배운 점:** 재계획 분기가 구현됐다는 사실과 실제 모델이 좋은 대안을 찾는다는 것은 다른 검증 대상입니다. 대역 테스트의 성공을 실제 모델의 성공으로 확대하지 않았습니다.

### 11.4 화면 위아래의 밝은 띠

**현상:** 어두운 앱 프레임 위아래에 밝은 여백이 드러났습니다.

**원인·해결:** 카드의 세로 margin이 `body` 밖으로 합쳐지고 상위 배경이 드러날 수 있는 구조였습니다. [interface.css](frontend/interface.css)에서 `body`의 `display: flow-root`와 최소 높이, `html` 프레임 배경을 지정했습니다. 기능·API·카드 안쪽 여백은 변경하지 않았으며 이번 신규 웹 캡처에서 상단 띠 제거를 확인했습니다.

## 12. 프로젝트 성과 및 회고

### 확인한 결과

| 결과 | 검증 범위 |
|---|---|
| 서로 다른 외부 API 3종·Tool4개 | 실제 정부24/KOSIS/KCI, 검색 ID→상세 호출 |
| 예시 프로젝트3개 | 청년 지원정보 길잡이 / 아이돌봄 정보 연결 / 장애인 복지정보 동행 |
| 문서·일정 통합 | 예시마다 11항목 문서·아이디어3종·330분/9구간 일정 저장·재조회 |
| 자동 검사223개 | 이전 최종 회귀: Python189개 + JavaScript34개 통과. 대역·격리 DB 시험 |
| 실제 동일 요청3회 | 모두 completed, Tool실행1회·모델2회, 관측 시간5.48/5.06/6.00초 |
| 실패 진단 | 실제 빈 결과 재계획2회 종료, 통제된 AUTH_ERROR 주입 시 partial·로그 완결 |
| 파일 출력 | 저장본3개의 Markdown·CSV200, 문서 구조·9구간·330분·BOM 확인 |

실행 시간은 작은 표본의 관측값이며 SLA·부하 성능이나 개선율을 의미하지 않습니다. 사용자 탐색 시간 감소·만족도·정책 효과는 측정하지 않았습니다.

### 회고

- **기획과 구현의 연결:** “어떤 화면을 만들까”에서 출발해 자료·조건·문서·일정이 어떻게 이어져야 하는지 판단하는 경험을 했습니다.
- **검증 가능한 AI:** 모델이 문장을 잘 쓰는 것과 출처·조건·시간이 맞는 것은 다르므로, 코드의 책임과 로그의 역할을 분리했습니다.
- **사용자 흐름:** 선택 기능이 있어도 대화와 멀리 떨어져 있으면 발견하기 어렵다는 피드백을 반영해 메시지 안에서 다음 행동을 고르도록 바꿨습니다.
- **근거의 한계:** 제목 검색·문자열·메타데이터는 의미 검토를 대신하지 못합니다. 미확인을 드러내는 표현도 제품 설계의 일부로 다뤘습니다.

### 남은 범위

모델의 별도 Tool 선택 이유 요약, 문서 특정 구간 AI 수정은 미구현입니다. 로그 평가를 계획에 반영하는 심화 Agent·간트·실제 통계 수치 조회는 후속 과제입니다. 모바일/접근성 전체 점검·공식 양식 대조·자료 의미 검토·실제 교육생 상호 점검도 완료로 표시하지 않았습니다.

현재 서비스는 로컬 교육용입니다. 실제 운영에는 사용자 인증·권한, 보관/삭제 정책, 동시성·다중 워커 복구, API별 이용 조건·한도 검토를 추가해야 합니다.

## 13. 설치 및 실행 방법

### 환경 구성 — Windows Git Bash, 프로젝트 루트

```bash
py -3.12 -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
cp .env.example .env
```

`.env`에 본인 키를 설정합니다. 이미 설정한 파일은 덮어쓰지 않습니다.

```dotenv
GOV24_API_KEY=본인_키
KOSIS_API_KEY=본인_키
KCI_API_KEY=본인_키
GMS_API_KEY=본인_키
GMS_BASE_URL=https://gms.ssafy.io/gmsapi/api.openai.com/v1
GMS_MODEL=gpt-5-nano
```

| 키·출처 | 발급 경로·사용 범위 |
|---|---|
| 정부24 | [공공데이터포털의 해당 API](https://www.data.go.kr/data/15113968/openapi.do) 활용 신청·승인·인증키 확인 |
| KOSIS | [공유서비스](https://kosis.kr/openapi/) 활용 신청·인증키 확인 |
| KCI | [Open API 인증키 신청/관리](https://www.kci.go.kr/kciportal/po/openapi/openApiKeyRequest.kci) 안내·승인 범위 확인 |
| GMS | [SSAFY GMS](https://gms.ssafy.io/)의 본인 교육 계정 설정·모델/사용량 확인 |

외부 정보의 제목·출처·제공시점을 표시합니다. KCI 원문·초록은 복제 제공하지 않으며, 상업적 재배포와 정확한 계정별 한도는 추가 확인 대상입니다. 상세 발급·이용 조건은 기존 제출용 README의 API 절에 정리돼 있습니다. `.env`와 실제 SQLite 파일은 Git에서 제외합니다.

### 실행

```bash
./.venv/Scripts/python.exe -X utf8 -m backend.db
./.venv/Scripts/python.exe -X utf8 -m uvicorn backend.main:app --reload
```

[서비스 열기](http://127.0.0.1:8000/) · [API 문서](http://127.0.0.1:8000/docs). 초기화는 기존 데이터를 지우지 않으며 종료는 서버 터미널의 Ctrl+C입니다.

PowerShell에서는 `./.venv/Scripts/python.exe` 대신 `.\.venv\Scripts\python.exe`를 사용합니다.

### 검증된 예시 복원과 테스트

빈 DB에 예시3개를 넣으려면 다음을 실행합니다. 실제 조회 결과의 스냅샷을 복원하므로 새 API/GMS 호출은 하지 않습니다. 기존 데이터가 있으면 교체를 거부합니다.

```bash
./.venv/Scripts/python.exe -X utf8 tests/seed_demo.py
./.venv/Scripts/python.exe -X utf8 -m unittest discover -s tests -p 'test_*.py'
node --test tests/test_frontend.mjs tests/test_conversation.mjs tests/test_workflow.mjs tests/test_notifications.mjs tests/test_calendar.mjs
```

Node.js는 JavaScript 테스트에만 필요합니다. 앱 실행에는 별도 프론트 빌드가 없습니다. 기존 데이터를 모두 삭제하는 `--replace` 옵션은 의도적으로 전체 교체할 때만 사용합니다.
