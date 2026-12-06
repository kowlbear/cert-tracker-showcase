"""코파일럿 도구 결과 봉투 (agent/tools.json notes, AC-AI-02-1).

성공 {ok: true, data}, 실패 {ok: false, error: {code, message, retryable, request_id}}.
코드 집합은 tools.json 정본: INVALID_ARGUMENT, NOT_FOUND, UPSTREAM_TIMEOUT, UPSTREAM_UNAVAILABLE,
FORBIDDEN, INTERNAL. 도구는 예외를 밖으로 던지지 않는다 — 모든 예외를 여기서 이 코드들로 바꾼다.

- 타사 데이터는 RLS 때문에 "없음"으로 보이므로 NOT_FOUND다(존재를 알리지 않는다).
- 예상 못 한 예외는 INTERNAL로 감싸고 내부 메시지를 내보내지 않는다
  (로그에는 request_id·예외 타입만).
"""

from __future__ import annotations

import logging
from typing import Any, Final

from sqlalchemy.exc import DBAPIError, DisconnectionError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.copilot.gateway import GatewayError
from app.errors import ApiError
from app.services.search_service import InvalidQuery

logger = logging.getLogger("app.copilot.tools")

INVALID_ARGUMENT: Final = "INVALID_ARGUMENT"
NOT_FOUND: Final = "NOT_FOUND"
UPSTREAM_TIMEOUT: Final = "UPSTREAM_TIMEOUT"
UPSTREAM_UNAVAILABLE: Final = "UPSTREAM_UNAVAILABLE"
FORBIDDEN: Final = "FORBIDDEN"
INTERNAL: Final = "INTERNAL"
ERROR_CODES: Final = frozenset(
    {INVALID_ARGUMENT, NOT_FOUND, UPSTREAM_TIMEOUT, UPSTREAM_UNAVAILABLE, FORBIDDEN, INTERNAL}
)

_DEFAULT_MESSAGES: Final = {
    INVALID_ARGUMENT: "도구 입력이 올바르지 않습니다",
    NOT_FOUND: "대상을 찾을 수 없습니다",
    UPSTREAM_TIMEOUT: "조회 시간이 초과되었습니다",
    UPSTREAM_UNAVAILABLE: "조회 대상 서비스를 잠시 사용할 수 없습니다",
    FORBIDDEN: "이 도구를 사용할 권한이 없습니다",
    INTERNAL: "도구 실행 중 오류가 발생했습니다",
}
_RETRYABLE: Final = frozenset({UPSTREAM_TIMEOUT, UPSTREAM_UNAVAILABLE})
_PG_QUERY_CANCELED: Final = "57014"  # statement_timeout 으로 끊긴 문장


class ToolError(Exception):
    """도구 층 오류. code 는 ERROR_CODES 중 하나."""

    def __init__(self, code: str, message: str | None = None, *, retryable: bool | None = None):
        if code not in ERROR_CODES:
            raise ValueError(f"모르는 도구 오류 코드: {code}")
        self.code = code
        self.message = message or _DEFAULT_MESSAGES[code]
        self.retryable = code in _RETRYABLE if retryable is None else retryable
        super().__init__(self.message)


class ToolTimeout(ToolError):
    """도구 예산(3초, 검색 4초)을 넘김."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(UPSTREAM_TIMEOUT, message)


def ok(data: Any) -> dict[str, Any]:
    return {"ok": True, "data": data}


def fail(error: ToolError, request_id: str) -> dict[str, Any]:
    return {
        "ok": False,
        "error": {
            "code": error.code,
            "message": error.message,
            "retryable": error.retryable,
            "request_id": request_id,
        },
    }


def _from_api_error(exc: ApiError) -> ToolError:
    status = exc.status_code
    if status == 404:
        return ToolError(NOT_FOUND, exc.message)
    if status in (401, 403):
        return ToolError(FORBIDDEN, exc.message)
    if status in (400, 409, 413, 422):  # 409 ambiguous_code 포함: 입력을 바꾸면 해결된다
        return ToolError(INVALID_ARGUMENT, exc.message)
    if status == 504:
        return ToolError(UPSTREAM_TIMEOUT)
    if status in (502, 503):
        return ToolError(UPSTREAM_UNAVAILABLE)
    return ToolError(INTERNAL)


def to_tool_error(exc: BaseException, *, request_id: str, tool: str) -> ToolError:
    """예외 → 도구 오류. 모르는 예외는 INTERNAL(메시지는 고정, 로그에는 타입만)."""
    if isinstance(exc, ToolError):
        return exc
    if isinstance(exc, ApiError):
        return _from_api_error(exc)
    if isinstance(exc, InvalidQuery):
        return ToolError(INVALID_ARGUMENT, str(exc))
    if isinstance(exc, GatewayError):
        code = exc.code if exc.code in ERROR_CODES else INTERNAL
        message = None if code == INTERNAL else exc.message
        return ToolError(code, message, retryable=exc.retryable and code != INTERNAL)
    if isinstance(exc, DBAPIError):
        if getattr(exc.orig, "sqlstate", None) == _PG_QUERY_CANCELED:
            return ToolError(UPSTREAM_TIMEOUT)
        if exc.connection_invalidated:
            return ToolError(UPSTREAM_UNAVAILABLE)
    if isinstance(exc, PoolTimeoutError | DisconnectionError):
        return ToolError(UPSTREAM_UNAVAILABLE)
    logger.error(
        "copilot tool internal error",
        extra={"request_id": request_id, "tool": tool, "error_type": type(exc).__name__},
    )
    return ToolError(INTERNAL)
