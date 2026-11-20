"""모델에게 보여줄 명세와 실제 실행 함수를 등록한다. 임의 함수 실행 금지."""
from copy import deepcopy
from dataclasses import dataclass
from typing import Callable

from .common import ToolContext
from .kosis import StatisticsInput, search_statistics
from .gov24 import PublicServicesInput, search_public_services
from .kci import ResearchInput, ResearchDetailInput, search_research, get_research_detail


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_model: type
    func: Callable
    provider: str

    def specification(self):
        parameters = deepcopy(self.input_model.model_json_schema())
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": parameters,
            # limit는 선택 입력이다. strict 모드의 '모든 필드 required'와 혼동하지 않는다.
            "strict": False,
        }}


TOOLS = {
    "search_statistics": Tool(
        name="search_statistics",
        description=("사회문제 조사에 필요한 국가통계표 후보의 제목·출처·수록기간을 찾을 때 사용합니다. "
                     "실제 수치나 증감률은 반환하지 않습니다. 인사·문장 수정에는 사용하지 않습니다. "
                     "검색어에는 찾을 지표의 핵심 개념을 사용하고, 결과의 관련성은 따로 판단해야 합니다."),
        input_model=StatisticsInput, func=search_statistics, provider="KOSIS",
    ),
    "search_public_services": Tool(
        name="search_public_services",
        description=("사회문제와 관련된 기존 공공지원 서비스를 확인할 때 사용합니다. "
                     "정부24 목록의 첫 최대 5페이지(페이지당 100건)를 조회한 뒤, "
                     "서비스명·대상·지원내용에서 검색어의 모든 단어를 비교합니다. "
                     "전체 검색이 아니며 신청 가능 여부나 자격을 판정하지 않습니다."),
        input_model=PublicServicesInput, func=search_public_services, provider="GOV24",
    ),
    "search_research": Tool(
        name="search_research",
        description=("사회문제와 관련된 논문 후보의 제목·ID·발행시점·출처를 찾을 때 사용합니다. "
                     "KCI 제목 검색이며 연구 결론이나 초록 본문은 제공하지 않습니다. "
                     "후보 상세정보가 필요하면 반환된 article_id로 get_research_detail을 호출합니다."),
        input_model=ResearchInput, func=search_research, provider="KCI",
    ),
    "get_research_detail": Tool(
        name="get_research_detail",
        description=("KCI 검색 결과에서 선택한 실제 article_id로 논문 상세 메타데이터를 확인합니다. "
                     "제목·출처·발행시점·분야와 초록 존재 여부를 제공합니다. "
                     "ID를 추측하지 말고 검색 결과를 사용하세요. 초록 본문과 연구 결론은 반환하지 않습니다."),
        input_model=ResearchDetailInput, func=get_research_detail, provider="KCI",
    ),
}


def catalog():
    return [tool.specification() for tool in TOOLS.values()]


def run_tool(name, arguments):
    tool = TOOLS.get(name) if isinstance(name, str) else None
    if tool is None:
        return ToolContext("registry").failure("INVALID_INPUT", "등록되지 않은 Tool입니다.", stage="input")
    if not isinstance(arguments, dict):
        return ToolContext(tool.provider).failure("INVALID_INPUT", "Tool 입력은 객체여야 합니다.", stage="input")
    try:
        return tool.func(**arguments)
    except Exception:
        # 예상하지 못한 구현 오류도 서비스 밖으로 전파하거나 비밀값을 노출하지 않는다.
        return ToolContext(tool.provider).failure("API_ERROR", "Tool 처리 중 예상하지 못한 오류가 발생했습니다.", stage="internal")
