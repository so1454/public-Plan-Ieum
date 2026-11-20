"""출처·고유 건수·문자열 조건·날짜 정밀도를 규칙으로 판정한다. 의미 평가는 별개다."""
import calendar
import re
from datetime import date
from urllib.parse import urlsplit

KINDS = {"search_statistics":"statistics", "search_public_services":"public_services",
         "search_research":"research", "get_research_detail":"research"}
SEARCH_TOOLS = {"statistics":"search_statistics", "public_services":"search_public_services", "research":"search_research"}


def source_identity(kind, item):
    if kind == "statistics" and item.get("org_id") and item.get("table_id"):
        return f"statistics:{item['org_id']}:{item['table_id']}"
    if kind == "public_services" and item.get("service_id"):
        return f"public_services:{item['service_id']}"
    if kind == "research" and item.get("article_id"):
        return f"research:{item['article_id']}"
    return None


def collect_sources(tool_results):
    sources = {}
    for call in tool_results:
        kind = KINDS.get(call["tool_name"])
        if not kind:
            continue
        for item in call["result"].get("data") or []:
            identifier = source_identity(kind, item)
            if not identifier:
                continue
            merged = sources.get(identifier, {})
            merged.update({key:value for key,value in item.items() if value is not None})
            retrieved_at = call['result'].get('meta', {}).get('retrieved_at')
            if retrieved_at:
                merged['retrieved_at'] = retrieved_at
            merged.update(source_id=identifier, kind=kind)
            sources[identifier] = merged
    return list(sources.values())


def date_interval(raw):
    if not isinstance(raw,str):
        return None
    value = raw.strip()
    try:
        if re.fullmatch(r"[1-9]\d{3}",value):
            year = int(value)
            return date(year,1,1), date(year,12,31)
        if re.fullmatch(r"\d{4}-\d{2}",value) or re.fullmatch(r"\d{6}",value):
            digits = value.replace("-", "")
            year, month = int(digits[:4]), int(digits[4:6])
            return date(year,month,1), date(year,month,calendar.monthrange(year,month)[1])
        if re.fullmatch(r"\d{8}(\d{6})?",value):
            day = date(int(value[:4]),int(value[4:6]),int(value[6:8]))
            return day, day
        if re.match(r"\d{4}-\d{2}-\d{2}($|T| )",value):
            day = date.fromisoformat(value[:10])
            return day, day
    except ValueError:
        pass
    return None


def evaluate(tool_results, constraints):
    minimum = constraints["minimum_counts"]
    counts = {kind:0 for kind in minimum}
    evaluations, valid = [], []
    seen_dois = set()
    lower = date.fromisoformat(constraints["date_from"]) if constraints["date_from"] else date.min
    upper = date.fromisoformat(constraints["date_to"]) if constraints["date_to"] else date.max
    has_period = bool(constraints["date_from"] or constraints["date_to"])
    for item in collect_sources(tool_results):
        reasons = []
        try:
            url = urlsplit(item.get("source_url") or "")
            source_valid = url.scheme in {"http","https"} and bool(url.hostname) and not url.username and not url.password
        except ValueError:
            source_valid = False
        if not source_valid or not item.get("title"):
            reasons.append("제목 또는 출처를 확인할 수 없음")
        content = " ".join(str(item.get(key) or "") for key in (
            "title","contents","target","support_content","category","journal","publisher")).casefold()
        missing = [word for word in constraints["required_terms"] if word.casefold() not in content]
        if missing:
            reasons.append("필수 단어 미포함: " + ", ".join(missing))
        date_status = "not_requested"
        if has_period:
            field = {"statistics":"period_end","public_services":"updated_at","research":"publication_date"}[item["kind"]]
            interval = date_interval(item.get(field))
            if interval is None:
                date_status = "unknown"
                reasons.append("날짜 또는 정밀도 미확인")
            elif interval[1] < lower or interval[0] > upper:
                date_status = "outside"
                reasons.append("지정 기간 밖")
            elif interval[0] < lower or interval[1] > upper:
                date_status = "unknown_boundary"
                reasons.append("날짜 정밀도 때문에 기간 경계 판정 불가")
            else:
                date_status = "within"
        if item["kind"] == "research" and constraints["require_research_detail"] and "abstract_available" not in item:
            reasons.append("요청한 논문 상세 메타데이터 미확인")
        doi = str(item.get("doi") or "").strip().casefold()
        if item["kind"] == "research" and doi and doi in seen_dois:
            reasons.append("동일 DOI의 중복 자료")
        if not reasons:
            counts[item["kind"]] += 1
            valid.append(item)
            if item["kind"] == "research" and doi:
                seen_dois.add(doi)
        evaluations.append({"source_id":item["source_id"],"kind":item["kind"],
                            "valid":not reasons,"date_status":date_status,"reasons":reasons})
    missing_counts = {kind:max(0,minimum[kind]-counts[kind]) for kind in minimum}
    return {"passed":not any(missing_counts.values()), "requested_counts":minimum,
            "valid_counts":counts,"missing_counts":missing_counts,"evaluations":evaluations,
            "valid_sources":valid,"scope":"ID/출처/문자열 필수 단어/기간/고유 건수",
            "semantic_review_required":True}
