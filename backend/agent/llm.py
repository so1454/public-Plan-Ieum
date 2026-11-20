"""GMS HTTP 통신. 오류 본문·키·요청 헤더는 외부에 반환하지 않는다."""
import os

import requests

from .. import config

DRAFT_MAX_COMPLETION_TOKENS = 6144


class ModelError(Exception):
    def __init__(self, code, safe_message):
        self.code = code
        self.safe_message = safe_message
        super().__init__(safe_message)


def complete(messages, tools=None, *, max_completion_tokens=3072):
    key, base, model = [os.getenv(name, "").strip() for name in (
        "GMS_API_KEY", "GMS_BASE_URL", "GMS_MODEL")]
    if not all((key, base, model)):
        raise ModelError("GMS_CONFIG_MISSING", "GMS 키·주소·모델 설정을 확인하세요.")
    payload = {"model":model, "messages":messages,
               "reasoning_effort":"low", "max_completion_tokens":max_completion_tokens}
    if max_completion_tokens > 3072:
        payload['response_format']={'type':'json_object'}
    if tools:
        payload.update(tools=tools, tool_choice="auto", parallel_tool_calls=False)
    try:
        response = requests.post(base.rstrip("/") + "/chat/completions",
            headers={"Authorization":f"Bearer {key}"}, json=payload,
            timeout=(5, 60 if max_completion_tokens > 3072 else 30))
    except requests.Timeout:
        raise ModelError("GMS_TIMEOUT", "모델 응답 시간이 초과됐습니다.") from None
    except requests.RequestException:
        raise ModelError("GMS_CONNECTION_ERROR", "모델에 연결하지 못했습니다.") from None
    if response.status_code != 200:
        code = "GMS_AUTH_ERROR" if response.status_code in {401,403} else "GMS_API_ERROR"
        raise ModelError(code, "모델 요청에 실패했습니다. 설정과 이용 상태를 확인하세요.")
    try:
        body = response.json()
    except ValueError:
        raise ModelError("GMS_PARSE_ERROR", "모델 응답 형식을 읽지 못했습니다.") from None
    choices = body.get("choices") if isinstance(body, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ModelError("GMS_PARSE_ERROR", "모델 응답 항목이 없습니다.")
    choice = choices[0]
    message = choice.get("message")
    if not isinstance(message, dict) or choice.get("finish_reason") not in {"stop","tool_calls"}:
        raise ModelError("GMS_INCOMPLETE", "모델 응답이 생성 한도에서 중단됐습니다." if choice.get('finish_reason')=='length'
                         else "모델이 완전한 응답을 반환하지 않았습니다.")
    calls = message.get("tool_calls") or []
    if not isinstance(calls, list):
        raise ModelError("GMS_PARSE_ERROR", "모델의 도구 요청 형식이 올바르지 않습니다.")
    ids = set()
    for call in calls:
        if not isinstance(call, dict) or not isinstance(call.get("id"),str) or not call["id"] or call["id"] in ids:
            raise ModelError("GMS_PARSE_ERROR", "도구 요청 식별자가 올바르지 않습니다.")
        fn = call.get("function")
        if not isinstance(fn, dict) or not isinstance(fn.get("name"),str) or not isinstance(fn.get("arguments"),str):
            raise ModelError("GMS_PARSE_ERROR", "도구 이름·입력 형식이 올바르지 않습니다.")
        ids.add(call["id"])
    return {"role":"assistant", "content":message.get("content"), **({"tool_calls":calls} if calls else {})}
