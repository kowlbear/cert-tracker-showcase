"""SSE 스트림 실행기 (agent-copilot-spec 6.4, AC-AI-01-1·2, AC-NFR-4).

- 그래프는 별도 태스크로 돌고, 노드가 낸 이벤트를 큐에서 꺼내 SSE 로 보낸다.
- 종료 이벤트(done 또는 error)는 여기서만, 정확히 하나 낸다.
- 15초(COPILOT_KEEPALIVE_S) 동안 보낼 이벤트가 없으면 keepalive 주석(`: keepalive`).
- 전체 상한(COPILOT_STREAM_TIMEOUT_S, 90초)을 넘으면 그래프를 취소하고 error(LLM_TIMEOUT).
- 클라이언트가 끊으면(Starlette 가 응답 이터레이터를 취소) finally 에서 그래프 태스크를 취소한다.
  취소는 진행 중인 모델 스트림(HTTP 응답을 닫음)과 도구 대기(asyncio)까지 전파된다.
  이미 스레드에서 돌던
  DB 도구 호출은 자기 기한(3초/4초, statement_timeout) 안에 끝나고 결과는 버려진다.
- 응답 헤더: 버퍼링·압축 끔
  (Cache-Control no-transform, X-Accel-Buffering no, Content-Encoding identity).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any, Final

from app.copilot.events import (
    INTERNAL,
    KEEPALIVE,
    LLM_TIMEOUT,
    LLM_UNAVAILABLE,
    Emitter,
    Event,
    format_sse,
    terminal,
)
from app.copilot.gateway import GatewayError

logger = logging.getLogger("app.copilot")

SSE_HEADERS: Final = {
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
    "Content-Encoding": "identity",
}

GraphRunner = Callable[[], Awaitable[Any]]
# 그래프가 끝난 뒤(성공) done 데이터를 만든다(답변 저장 포함). 실패 시 예외.
Finisher = Callable[[], Awaitable[dict[str, Any]]]
# 실패·시간 초과 때 부분 결과를 남긴다(최선 노력, 예외를 삼킨다)
Aborter = Callable[[str], Awaitable[None]]
# 클라이언트 끊김 때 부분 결과 저장(취소된 응답 범위 밖의 별도 태스크로 돈다)
Disconnected = Callable[[], Awaitable[None]]
_BACKGROUND: set[asyncio.Task[None]] = set()  # 실행 중인 끊김 저장 태스크(GC 방지)


def error_for(exc: BaseException) -> tuple[str, str, bool]:
    """예외 → (code, message, retryable). 내부 메시지는 내보내지 않는다."""
    if isinstance(exc, GatewayError):
        if exc.code == "UPSTREAM_TIMEOUT":
            return LLM_TIMEOUT, "AI 모델 응답 시간이 초과되었습니다", True
        return LLM_UNAVAILABLE, "AI 모델을 잠시 사용할 수 없습니다", exc.retryable
    return INTERNAL, "답변을 만드는 중 오류가 발생했습니다", False


async def run_stream(
    *,
    emitter: Emitter,
    run_graph: GraphRunner,
    finish: Finisher,
    abort: Aborter,
    started: float,
    on_disconnect: Disconnected | None = None,
    total_timeout_s: float,
    keepalive_s: float,
) -> AsyncIterator[bytes]:
    request_id = emitter.request_id
    queue = emitter.queue
    seq = 0
    ended = False  # 종료 처리(저장·종료 이벤트)에 들어갔는가. 아니면 끊김으로 끝난 것
    task = asyncio.create_task(run_graph())
    getter: asyncio.Task[Event] | None = None

    def out(event: Event) -> bytes:
        nonlocal seq
        seq += 1
        return format_sse(event, seq)

    try:
        while True:
            remaining = started + total_timeout_s - time.monotonic()
            if remaining <= 0:
                ended = True
                task.cancel()
                with contextlib.suppress(BaseException):
                    await asyncio.wait({task}, timeout=1.0)
                while not queue.empty():  # 상한 전에 나온 이벤트는 먼저 보낸다
                    yield out(queue.get_nowait())
                await abort(LLM_TIMEOUT)
                logger.warning("copilot stream timeout", extra={"request_id": request_id})
                yield out(
                    terminal(
                        "error",
                        request_id,
                        code=LLM_TIMEOUT,
                        message=f"응답 시간 상한({int(total_timeout_s)}초)을 넘었습니다",
                        retryable=True,
                    )
                )
                return
            if getter is None:
                getter = asyncio.create_task(queue.get())
            done, _ = await asyncio.wait(
                {getter, task},
                timeout=min(keepalive_s, remaining),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if getter in done:
                yield out(getter.result())
                getter = None
                continue
            if task in done:
                ended = True
                getter.cancel()
                getter = None
                while not queue.empty():
                    yield out(queue.get_nowait())
                exc = asyncio.CancelledError() if task.cancelled() else task.exception()
                if exc is None:
                    try:
                        data = await finish()
                    except Exception as fin_exc:  # 저장 실패도 종료 이벤트 하나로
                        logger.error(
                            "copilot finish failed",
                            extra={"request_id": request_id, "error_type": type(fin_exc).__name__},
                        )
                        yield out(
                            terminal("error", request_id, code=INTERNAL,
                                     message="답변을 저장하지 못했습니다", retryable=True)
                        )  # fmt: skip
                        return
                    yield out(terminal("done", request_id, **data))
                    return
                code, message, retryable = error_for(exc)
                logger.warning(
                    "copilot graph failed",
                    extra={"request_id": request_id, "error_type": type(exc).__name__},
                    # 예상 못 한 오류만 스택을 남긴다(게이트웨이 오류는 코드로 충분)
                    exc_info=None if isinstance(exc, GatewayError) else exc,
                )
                await abort(code)
                yield out(
                    terminal("error", request_id, code=code, message=message, retryable=retryable)
                )
                return
            if not done:
                yield KEEPALIVE
    finally:
        if getter is not None:
            getter.cancel()
        if not task.done():
            task.cancel()  # 클라이언트 끊김·상한: 모델·도구 호출까지 취소 전파
        if not ended and on_disconnect is not None:
            # 이 제너레이터는 취소 범위 안이라 여기서 await 할 수 없다 — 별도 태스크(shield 효과)
            saver = asyncio.get_running_loop().create_task(on_disconnect())
            _BACKGROUND.add(saver)
            saver.add_done_callback(_BACKGROUND.discard)
