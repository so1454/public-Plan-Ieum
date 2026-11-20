"""정부24 목록을 제한적으로 조회하고 로컬에서 검색어를 비교한다."""
import os
from urllib.parse import unquote, urlsplit

import requests
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError

from .. import config
from .common import ToolContext

URL = "https://api.odcloud.kr/api/gov24/v3/serviceList"
PAGE_SIZE = 100
SEARCH_FIELDS = ("서비스명", "지원대상", "지원내용", "서비스목적요약")


class PublicServicesInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, strict=True, extra="forbid")
    query: str = Field(min_length=1, max_length=200, description="서비스 자료에서 찾을 검색어. 공백으로 나눈 모든 단어가 있어야 일치")
    limit: StrictInt = Field(default=3, ge=1, le=10, description="반환할 후보 수. 1~10")
    max_pages: StrictInt = Field(default=3, ge=1, le=5, description="첫 페이지부터 탐색할 최대 페이지 수. 페이지당 100건, 전체 검색 아님")


def text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def normalize(item):
    service_id, title, source_url = [text(item.get(key)) for key in (
        "서비스ID", "서비스명", "상세조회URL")]
    if not all((service_id, title, source_url)):
        return None
    try:
        url = urlsplit(source_url)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
            return None
    except ValueError:
        return None
    return {
        "service_id": service_id, "title": title,
        "agency": text(item.get("소관기관명")),
        "target": text(item.get("지원대상")),
        "support_content": text(item.get("지원내용")),
        "application_deadline": text(item.get("신청기한")),
        "updated_at": text(item.get("수정일시")),
        "source_url": source_url,
        "match_reason": "조회 범위의 서비스명·지원대상·지원내용·목적에서 모든 검색 단어를 확인했습니다.",
        "limitations": ["제한된 페이지의 문자열 검색이며 전체 서비스를 검색한 결과가 아닙니다.",
                        "현재 신청 가능 여부와 사용자 자격·지역·기간 적합성은 추가 확인이 필요합니다."],
    }


def search_public_services(**arguments):
    context = ToolContext("GOV24")
    try:
        inputs = PublicServicesInput.model_validate(arguments)
    except ValidationError:
        return context.failure("INVALID_INPUT", "검색어·반환 건수(1~10)·페이지 상한(1~5)을 확인하세요.", stage="input")
    key = os.getenv("GOV24_API_KEY", "").strip()
    if not key:
        return context.failure("API_KEY_MISSING", "정부24 인증키 설정이 필요합니다.", stage="auth")
    results, seen = [], set()
    words = inputs.query.casefold().split()
    scope = {"max_pages": inputs.max_pages, "per_page": PAGE_SIZE, "pages_requested": [],
             "pages_scanned": [], "received_count": 0, "excluded_missing_fields": 0,
             "search_mode": "bounded_local_all_words", "stop_reason": "page_limit"}

    def fail(code, message, *, retryable=False, stage="request"):
        scope["stop_reason"] = "error"
        return context.failure(code, message, retryable=retryable, stage=stage,
                               partial_data=results or None, **scope)

    for page in range(1, inputs.max_pages + 1):
        scope["pages_requested"].append(page)
        try:
            response = requests.get(URL, params={"serviceKey": unquote(key), "page": page,
                "perPage": PAGE_SIZE, "returnType": "JSON"}, timeout=(5, 10))
        except requests.Timeout:
            return fail("TIMEOUT", "정부24 응답 시간이 초과됐습니다.", retryable=True)
        except requests.ConnectionError:
            return fail("API_ERROR", "정부24에 연결하지 못했습니다.", retryable=True)
        except requests.RequestException:
            return fail("API_ERROR", "정부24 요청을 처리하지 못했습니다.")
        status = response.status_code
        scope["http_status"] = status
        if status in {401, 403}:
            return fail("AUTH_ERROR", "정부24 인증 또는 접근 권한을 확인하세요.", stage="auth")
        if status == 429:
            return fail("RATE_LIMIT", "정부24 호출 한도에 도달했습니다.")
        if status != 200:
            return fail("API_ERROR", "정부24가 정상 응답을 반환하지 않았습니다.", retryable=status >= 500)
        try:
            body = response.json()
        except ValueError:
            return fail("PARSE_ERROR", "정부24 응답 형식을 읽지 못했습니다.", stage="parse")
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            return fail("API_ERROR", "정부24 서비스 목록을 확인하지 못했습니다.", stage="provider")
        items = body["data"]
        scope["pages_scanned"].append(page)
        scope["received_count"] += len(items)
        for raw in items:
            if not isinstance(raw, dict):
                continue
            searchable = " ".join(text(raw.get(field)) or "" for field in SEARCH_FIELDS).casefold()
            if not all(word in searchable for word in words):
                continue
            item = normalize(raw)
            if item is None:
                scope["excluded_missing_fields"] += 1
                continue
            if item["service_id"] not in seen:
                seen.add(item["service_id"])
                results.append(item)
            if len(results) >= inputs.limit:
                scope["stop_reason"] = "result_limit"
                break
        if len(results) >= inputs.limit:
            break
        if len(items) < PAGE_SIZE:
            scope["stop_reason"] = "source_end"
            break
    if results:
        return context.success(results, **scope)
    code = "MISSING_FIELD" if scope["excluded_missing_fields"] else "NO_RESULTS"
    return context.failure(code, "조회한 페이지 범위에서 ID·제목·출처를 갖춘 일치 후보를 찾지 못했습니다.",
                           stage="normalize", **scope)
