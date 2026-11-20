"""KCI XML을 공통 Tool 계약으로 변환한다. 초록 본문은 반환·저장하지 않는다."""
import os
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

import requests
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError

from .. import config
from .common import ToolContext

URL = "https://open.kci.go.kr/po/openapi/openApiSearch.kci"


class ResearchInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, strict=True, extra="forbid")
    query: str = Field(min_length=1, max_length=200, description="논문 제목에서 찾을 핵심 단어. 예: 청년. 요청 문장 전체를 넣지 않음")
    limit: StrictInt = Field(default=3, ge=1, le=10, description="반환할 후보 수. 1~10")


class ResearchDetailInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, strict=True, extra="forbid")
    article_id: str = Field(pattern=r"^ART[0-9]{1,20}$", description="검색 Tool이 반환한 실제 논문 ID")


def node_text(parent, path):
    node = parent.find(path)
    if node is None:
        return None
    value = "".join(node.itertext()).strip()
    return value or None


def request_xml(context, params):
    key = os.getenv("KCI_API_KEY", "").strip()
    if not key:
        return None, context.failure("API_KEY_MISSING", "KCI 인증키 설정이 필요합니다.", stage="auth")
    try:
        response = requests.get(URL, params={"key":key, **params}, timeout=(5, 10))
    except requests.Timeout:
        return None, context.failure("TIMEOUT", "KCI 응답 시간이 초과됐습니다.", retryable=True)
    except requests.ConnectionError:
        return None, context.failure("API_ERROR", "KCI에 연결하지 못했습니다.", retryable=True)
    except requests.RequestException:
        return None, context.failure("API_ERROR", "KCI 요청을 처리하지 못했습니다.")
    status = response.status_code
    if status in {401,403}:
        return None, context.failure("AUTH_ERROR", "KCI 인증 또는 접근 권한을 확인하세요.", stage="auth", http_status=status)
    if status == 429:
        return None, context.failure("RATE_LIMIT", "KCI 호출 한도에 도달했습니다.", http_status=status)
    if status != 200:
        return None, context.failure("API_ERROR", "KCI가 정상 응답을 반환하지 않았습니다.", retryable=status>=500, http_status=status)
    content = response.content
    if len(content) > 3_000_000 or b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
        return None, context.failure("PARSE_ERROR", "처리할 수 없는 XML 응답입니다.", stage="parse")
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return None, context.failure("PARSE_ERROR", "KCI XML 응답을 읽지 못했습니다.", stage="parse")
    # 네임스페이스가 붙어도 동일한 태그 경로를 사용한다.
    for node in root.iter():
        node.tag = node.tag.rsplit("}", 1)[-1]
    error_nodes = [node for node in root.iter() if node.tag.lower() in {
        "error", "errmsg", "errormessage", "error-message"}]
    # 빈 검색은 total=0 대신 resultMsg만 반환하는 실제 응답도 있다.
    if not root.findall(".//outputData/record"):
        error_nodes += root.findall(".//result/resultMsg")
    if error_nodes:
        message = " ".join("".join(node.itertext()) for node in error_nodes)
        compact = re.sub(r"\s+", "", message).lower()
        if compact in {"nodata", "noresults"} or ("검색결과" in compact and ("없" in compact or "0건" in compact)):
            code, safe = "NO_RESULTS", "해당 제목 검색에서 논문을 찾지 못했습니다."
        elif any(token in compact for token in ("key", "인증", "사용기간")):
            code, safe = "AUTH_ERROR", "KCI 인증키와 승인·사용기간을 확인하세요."
        elif any(token in message for token in ("파라미터", "검색 조건", "서비스")):
            code, safe = "INVALID_INPUT", "KCI 검색 조건을 확인하세요."
        else:
            code, safe = "API_ERROR", "KCI에서 오류 응답을 받았습니다."
        return None, context.failure(code, safe, stage="provider")
    if root.tag != "MetaData":
        return None, context.failure("PARSE_ERROR", "예상한 KCI 자료 응답이 아닙니다.", stage="parse")
    return root, None


def publication(record):
    year = node_text(record, "journalInfo/pub-year")
    month = node_text(record, "journalInfo/pub-mon")
    if not year or not re.fullmatch(r"[1-9][0-9]{3}", year):
        return None, "unknown"
    if month and month.isdigit() and 1 <= int(month) <= 12:
        return f"{year}-{int(month):02d}", "month"
    return year, "year"


def normalize(record, detail=False):
    article = record.find("articleInfo")
    if article is None:
        return None
    article_id = article.get("article-id")
    title = node_text(article, "title-group/article-title[@lang='original']") or node_text(article, "title-group/article-title")
    source = node_text(article, "url")
    if not article_id or not title or not source:
        return None
    try:
        url = urlsplit(source)
        if url.scheme not in {"http","https"} or not url.hostname or url.username or url.password:
            return None
    except ValueError:
        return None
    date, precision = publication(record)
    result = {
        "article_id":article_id, "title":title, "source_url":source,
        "publication_date":date, "date_precision":precision,
        "journal":node_text(record,"journalInfo/journal-name"),
        "publisher":node_text(record,"journalInfo/publisher-name"),
        "doi":node_text(article,"doi"),
        "limitations":["논문 메타데이터이며 연구 결론·품질을 검증한 결과가 아닙니다.",
                       "초록 본문은 저장·전송 범위 확인 전이라 반환하지 않습니다."],
    }
    if detail:
        summaries = [{"language":node.get("lang"), "characters":len("".join(node.itertext()).strip())}
                     for node in article.findall(".//abstract")]
        result.update(category=node_text(article,"article-categories"),
                      abstract_available=any(x["characters"] for x in summaries),
                      abstract_metadata=summaries)
    return result


def search_research(**arguments):
    context = ToolContext("KCI")
    try:
        inputs = ResearchInput.model_validate(arguments)
    except ValidationError:
        return context.failure("INVALID_INPUT", "논문 검색어와 반환 건수(1~10)를 확인하세요.", stage="input")
    root, error = request_xml(context, {"apiCode":"articleSearch", "title":inputs.query,
        "page":1, "displayCount":inputs.limit})
    if error is not None:
        return error
    records = root.findall(".//outputData/record")
    scope = {"page":1, "requested_limit":inputs.limit, "received_count":len(records),
             "provider_total":node_text(root,".//result/total")}
    if not records:
        if scope["provider_total"] == "0":
            return context.failure("NO_RESULTS", "해당 제목 검색에서 논문을 찾지 못했습니다.", stage="normalize", **scope)
        return context.failure("API_ERROR", "KCI 검색 결과 구조를 확인하지 못했습니다.", stage="provider", **scope)
    results, seen = [], set()
    for record in records:
        item = normalize(record)
        if item is not None and item["article_id"] not in seen:
            seen.add(item["article_id"])
            results.append(item)
    if not results:
        return context.failure("MISSING_FIELD", "논문 ID·제목·출처를 확인할 수 없습니다.", stage="normalize", **scope)
    # 공급자가 요청 건수를 지키지 않는 경우에도 내부 반환 상한을 유지한다.
    return context.success(results[:inputs.limit], **scope)


def get_research_detail(**arguments):
    context = ToolContext("KCI")
    try:
        inputs = ResearchDetailInput.model_validate(arguments)
    except ValidationError:
        return context.failure("INVALID_INPUT", "검색 결과의 실제 논문 ID를 전달하세요.", stage="input")
    root, error = request_xml(context, {"apiCode":"articleDetail", "id":inputs.article_id})
    if error is not None:
        return error
    records = root.findall(".//outputData/record")
    if not records:
        return context.failure("NO_RESULTS", "해당 논문의 상세정보를 찾지 못했습니다.", stage="normalize")
    matching = next((record for record in records if record.find("articleInfo") is not None
                     and record.find("articleInfo").get("article-id") == inputs.article_id), None)
    if matching is None:
        return context.failure("API_ERROR", "요청한 논문과 상세 응답의 ID가 다릅니다.", stage="normalize")
    item = normalize(matching, detail=True)
    if item is None:
        return context.failure("MISSING_FIELD", "논문의 제목과 출처를 확인할 수 없습니다.", stage="normalize")
    return context.success([item])
