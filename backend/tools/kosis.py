"""KOSIS 통계표 메타데이터 검색. 실제 통계 수치를 반환하지 않는다."""
import os
from urllib.parse import urlsplit

import requests
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError

from .. import config  # 루트 .env 로딩
from .common import ToolContext

URL = "https://kosis.kr/openapi/statisticsSearch.do"


class StatisticsInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, strict=True, extra="forbid")
    query: str = Field(min_length=1, max_length=200, description="통계표 제목의 핵심 검색어. 예: 청년 고용. '통계표', '찾아줘' 같은 지시어 제외")
    limit: StrictInt = Field(default=3, ge=1, le=10, description="반환할 후보 수. 1~10")


def text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def normalize(item):
    if not isinstance(item, dict):
        return None
    title, org_id, table_id, source_url = [text(item.get(key)) for key in (
        "TBL_NM", "ORG_ID", "TBL_ID", "LINK_URL")]
    if not all((title, org_id, table_id, source_url)):
        return None
    try:
        link = urlsplit(source_url)
        if link.scheme not in {"http", "https"} or not link.hostname:
            return None
        if link.username or link.password:
            return None
    except ValueError:
        return None
    return {
        "org_id": org_id, "table_id": table_id, "title": title,
        "agency": text(item.get("ORG_NM")),
        "period_start": text(item.get("STRT_PRD_DE")),
        "period_end": text(item.get("END_PRD_DE")),
        "source_url": source_url, "contents": text(item.get("CONTENTS")),
        "limitations": ["통계표 검색 정보이며 실제 수치는 조회하지 않았습니다.",
                        "자료의 관련성과 날짜 정밀도는 추가 확인이 필요합니다."],
    }


def search_statistics(**arguments):
    context = ToolContext("KOSIS")
    try:
        inputs = StatisticsInput.model_validate(arguments)
    except ValidationError:
        return context.failure("INVALID_INPUT", "검색어와 반환 건수(1~10)를 확인하세요.", stage="input")
    key = os.getenv("KOSIS_API_KEY", "").strip()
    if not key:
        return context.failure("API_KEY_MISSING", "KOSIS 인증키 설정이 필요합니다.", stage="auth")
    params = {
        "method": "getList", "apiKey": key, "searchNm": inputs.query,
        "format": "json", "content": "json", "jsonVD": "Y",
        "startCount": 1, "resultCount": inputs.limit,
    }
    scope = {"page": 1, "requested_limit": inputs.limit}
    try:
        response = requests.get(URL, params=params, timeout=(5, 10))
    except requests.Timeout:
        return context.failure("TIMEOUT", "KOSIS 응답 시간이 초과됐습니다.", retryable=True, **scope)
    except requests.ConnectionError:
        return context.failure("API_ERROR", "KOSIS에 연결하지 못했습니다.", retryable=True, **scope)
    except requests.RequestException:
        return context.failure("API_ERROR", "KOSIS 요청을 처리하지 못했습니다.", **scope)
    status = response.status_code
    scope["http_status"] = status
    if status in {401, 403}:
        return context.failure("AUTH_ERROR", "KOSIS 인증 또는 접근 권한을 확인하세요.", stage="auth", **scope)
    if status == 429:
        return context.failure("RATE_LIMIT", "KOSIS 호출 한도에 도달했습니다.", **scope)
    if status != 200:
        return context.failure("API_ERROR", "KOSIS가 정상 응답을 반환하지 않았습니다.", retryable=status >= 500, **scope)
    try:
        body = response.json()
    except ValueError:
        return context.failure("PARSE_ERROR", "KOSIS 응답 형식을 읽지 못했습니다.", stage="parse", **scope)
    if isinstance(body, dict):
        provider_code = str(body.get("err", body.get("errCode", "")))
        # 공식 FAQ의 오류 번호. 원문 오류 메시지나 요청 URL은 반환하지 않는다.
        errors = {
            "10": ("AUTH_ERROR", "KOSIS 인증키를 확인하세요.", False),
            "11": ("AUTH_ERROR", "KOSIS 인증키를 확인하세요.", False),
            "12": ("AUTH_ERROR", "KOSIS 인증키 유효기간을 확인하세요.", False),
            "20": ("INVALID_INPUT", "KOSIS 필수 조회 조건을 확인하세요.", False),
            "21": ("INVALID_INPUT", "KOSIS 조회 조건을 확인하세요.", False),
            "30": ("NO_RESULTS", "검색 조건에 해당하는 통계표가 없습니다.", False),
            "31": ("INVALID_INPUT", "조회 범위를 줄여야 합니다.", False),
            "40": ("RATE_LIMIT", "KOSIS 호출 한도에 도달했습니다.", False),
            "41": ("RATE_LIMIT", "KOSIS 데이터 조회 한도에 도달했습니다.", False),
            "42": ("AUTH_ERROR", "KOSIS 이용 제한을 확인하세요.", False),
            "50": ("API_ERROR", "KOSIS 서버 오류입니다.", True),
        }
        code, message, retryable = errors.get(provider_code, (
            "API_ERROR", "KOSIS에서 예상하지 못한 응답을 받았습니다.", False))
        return context.failure(code, message, retryable=retryable, stage="provider", **scope)
    if not isinstance(body, list):
        return context.failure("PARSE_ERROR", "통계표 목록 형식이 올바르지 않습니다.", stage="parse", **scope)
    if not body:
        return context.failure("NO_RESULTS", "검색 조건에 해당하는 통계표가 없습니다.", stage="normalize", **scope)
    results, seen = [], set()
    excluded = 0
    for raw in body:
        item = normalize(raw)
        if item is None:
            excluded += 1
            continue
        identifier = (item["org_id"], item["table_id"])
        if identifier not in seen:
            seen.add(identifier)
            results.append(item)
    scope.update(received_count=len(body), excluded_missing_fields=excluded)
    if not results:
        return context.failure("MISSING_FIELD", "ID·제목·출처를 확인할 수 있는 통계표가 없습니다.", stage="normalize", **scope)
    return context.success(results[:inputs.limit], **scope)
