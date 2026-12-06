"""구조화 로그(JSON 한 줄)와 요청 상관 ID. 이름·이메일은 남기지 않고 member_id만 남긴다."""

import json
import logging
from contextvars import ContextVar
from typing import Any

# 가변 dict를 담아 두면 스레드풀로 복사된 컨텍스트에서 바꾼 값도 미들웨어가 읽을 수 있다.
_ctx: ContextVar[dict[str, Any] | None] = ContextVar("log_ctx", default=None)


def start_request_context(request_id: str) -> dict[str, Any]:
    ctx: dict[str, Any] = {"request_id": request_id, "member_id": None}
    _ctx.set(ctx)
    return ctx


def set_member_id(member_id: str | None) -> None:
    ctx = _ctx.get()
    if ctx is not None:
        ctx["member_id"] = member_id


class ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        ctx = _ctx.get() or {}
        if not getattr(record, "request_id", None):
            record.request_id = ctx.get("request_id", "")
        if not getattr(record, "member_id", None):
            record.member_id = ctx.get("member_id")
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": getattr(record, "request_id", ""),
            "member_id": getattr(record, "member_id", None),
        }
        for key in ("method", "path", "status"):
            if hasattr(record, key):
                data[key] = getattr(record, key)
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False)


def setup_logging() -> None:
    """app.* 로거에 JSON 핸들러를 한 번만 붙인다."""
    logger = logging.getLogger("app")
    if any(isinstance(h.formatter, JsonFormatter) for h in logger.handlers):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(ContextFilter())
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
