"""성공과 실패 모두 ok/data/error/meta라는 동일한 계약으로 반환한다."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from time import monotonic
from uuid import uuid4


@dataclass
class ToolContext:
    provider: str
    started: float = field(default_factory=monotonic)
    query_id: str = field(default_factory=lambda: uuid4().hex)
    retrieved_at: str = field(default_factory=lambda: datetime.now(
        timezone(timedelta(hours=9))).isoformat())

    def meta(self, count=0, **extra):
        return {
            "provider": self.provider,
            "query_id": self.query_id,
            "elapsed_ms": round((monotonic() - self.started) * 1000),
            "retrieved_at": self.retrieved_at,
            "count": count,
            **extra,
        }

    def success(self, data, **meta):
        return {"ok": True, "data": data, "error": None,
                "meta": self.meta(count=len(data), **meta)}

    def failure(self, code, safe_message, *, retryable=False, stage="request", partial_data=None, **meta):
        return {
            "ok": False,
            "data": partial_data,
            "error": {"code": code, "safe_message": safe_message, "retryable": retryable},
            "meta": self.meta(count=len(partial_data) if partial_data else 0,
                              failure_stage=stage, partial=bool(partial_data), **meta),
        }
