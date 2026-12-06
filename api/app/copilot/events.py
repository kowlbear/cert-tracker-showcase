"""스트림 이벤트 (agent-copilot-spec 6.4, AC-AI-01-1).

이벤트 6종: agent · token · citation · proposal · done · error. 모든 이벤트 데이터에 request_id.
그래프 노드는 agent·token·citation·proposal 만 낸다. done/error 는 스트림 실행기(sse.py)만 낸다 —
그래서 한 스트림의 종료 이벤트는 정확히 하나다.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any, Final

EVENT_TYPES: Final = ("agent", "token", "citation", "proposal", "done", "error")
NODE_EVENTS: Final = frozenset({"agent", "token", "citation", "proposal"})
TERMINAL: Final = frozenset({"done", "error"})
KEEPALIVE: Final = b": keepalive\n\n"

# 오류 코드(6.4)
LLM_UNAVAILABLE: Final = "LLM_UNAVAILABLE"
LLM_TIMEOUT: Final = "LLM_TIMEOUT"
TOOL_FAILED: Final = "TOOL_FAILED"
INTERNAL: Final = "INTERNAL"


@dataclass(frozen=True)
class Event:
    name: str
    data: dict[str, Any]


def format_sse(event: Event, seq: int) -> bytes:
    body = json.dumps(event.data, ensure_ascii=False, separators=(",", ":"))
    return f"id: {seq}\nevent: {event.name}\ndata: {body}\n\n".encode()


class Emitter:
    """그래프 노드 → 스트림 실행기. 노드는 종료 이벤트를 낼 수 없다."""

    def __init__(self, request_id: str) -> None:
        self.request_id = request_id
        self.queue: asyncio.Queue[Event] = asyncio.Queue()

    def emit(self, event: str, /, **data: Any) -> None:
        if event not in NODE_EVENTS:
            raise ValueError(f"노드는 {event} 이벤트를 낼 수 없습니다")
        self.queue.put_nowait(Event(event, {**data, "request_id": self.request_id}))

    def agent(self, name: str, step: str, scenario: str | None) -> None:
        self.emit("agent", name=name, step=step, scenario=scenario)

    def token(self, text: str) -> None:
        if text:
            self.emit("token", text=text)


def terminal(event: str, request_id: str, /, **data: Any) -> Event:
    if event not in TERMINAL:
        raise ValueError(event)
    return Event(event, {**data, "request_id": request_id})
