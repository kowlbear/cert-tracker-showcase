"""[공개판] 코파일럿 실행 — 데모 응답 엔진.

원본 저장소의 코파일럿 엔진(LangGraph 그래프: router → gather → worker → critic, 읽기 도구 9종과
제안 도구 2종, 프롬프트, 규칙 기반 critic, 평가 세트)은 이 공개판에 없다.

이 모듈은 원본과 같은 인터페이스(라우터가 부르는 stream_answer)와 같은 SSE 이벤트 규약
(agent · token · citation · done · error, events.py·sse.py)을 지킨다. 모델을 부르지 않고,
대시보드와 같은 DB 뷰(progress_service.get_overview)를 코드가 읽어 고정 형식의 현황을 답한다.
그래서 웹의 코파일럿 패널(스트리밍, 근거 칩, 답변 저장)은 로컬에서 그대로 동작한다.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from typing import Any

from opentelemetry import trace

from app.config import Settings, server_today
from app.copilot.events import Emitter
from app.copilot.sse import run_stream
from app.db.session import SessionFactory, org_session
from app.services import copilot_service, progress_service
from app.services.copilot_service import Outcome, Prepared

SCENARIO = "demo"
ANSWER_SOURCE = "code"
INTERRUPTED_NOTE = "(응답이 중단되었습니다)"
NOTICE = (
    "[공개판 데모 응답] 이 저장소에는 실제 코파일럿 엔진(LangGraph 그래프, 규칙 기반 critic, "
    "프롬프트)이 없습니다. 아래 내용은 모델이 아니라 코드가 대시보드와 같은 DB 뷰에서 읽은 현황입니다."
)
CHUNK = 24  # 토큰 이벤트 하나에 보내는 글자 수(스트리밍 화면 확인용)
CHUNK_DELAY_S = 0.02


def _overview(factory: SessionFactory, prepared: Prepared, settings: Settings) -> dict[str, Any]:
    principal = prepared.principal
    with org_session(principal.organization_id, factory) as session:
        return progress_service.get_overview(session, principal, today=server_today(settings))


def compose(overview: dict[str, Any]) -> tuple[str, list[dict[str, str]]]:
    """현황 → (답변 글, 근거 칩). 사람 이름은 쓰지 않는다."""
    lines = [NOTICE, ""]
    citations: list[dict[str, str]] = []
    targets = overview.get("targets", [])
    if not targets:
        lines.append("- 등록된 인증 목표가 없습니다.")
    for t in targets:
        lines.append(
            f"- {t['target_code']} ({t['standard']}): 진척 {t['progress_pct']}%, "
            f"갭 {t['gap_count']}, {overview.get('deadline_window_days', 14)}일 안 기한 "
            f"{t['due_soon_count']}건"
        )
        citations.append({"type": "target", "id": t["target_code"], "title": t["name"]})
    lines.append(f"- 증적 승인 대기 {overview.get('pending_approval_count', 0)}건")
    lines.append("")
    lines.append("질문에 맞춘 답변·요구사항 해설·작업 제안은 공개판에서 제공하지 않습니다.")
    return "\n".join(lines), citations


async def stream_answer(
    *,
    settings: Settings,
    prepared: Prepared,
    gateway: Any,  # 원본과 같은 시그니처. 데모 엔진은 모델을 부르지 않는다
    factory: SessionFactory,
    request_id: str,
    tracer: trace.Tracer,
    started: float,
) -> AsyncIterator[bytes]:
    emitter = Emitter(request_id)
    state: dict[str, Any] = {"streamed": [], "text": "", "citations": [], "first_token_ms": None}

    async def run_graph() -> None:
        emitter.agent("demo", "start", SCENARIO)
        overview = await asyncio.to_thread(_overview, factory, prepared, settings)
        text, citations = compose(overview)
        state["text"], state["citations"] = text, citations
        for i in range(0, len(text), CHUNK):
            if state["first_token_ms"] is None:
                state["first_token_ms"] = int((time.monotonic() - started) * 1000)
            piece = text[i : i + CHUNK]
            state["streamed"].append(piece)
            emitter.token(piece)
            await asyncio.sleep(CHUNK_DELAY_S)
        for c in citations:
            emitter.emit("citation", **c)
        emitter.agent("demo", "end", SCENARIO)

    def outcome(*, failed: bool = False, note: str = "") -> Outcome:
        if failed:
            partial = "".join(state["streamed"]).rstrip()
            content = f"{partial}\n\n{note}".strip() if note else partial
        else:
            content = state["text"]
        source = ("interrupted" if note else "error") if failed else ANSWER_SOURCE
        return Outcome(
            content=content,
            scenario=SCENARIO,
            first_token_ms=state["first_token_ms"],
            citation_count=len(state["citations"]),
            meta={"answer_source": source, "annotated": False, "code_notices": [NOTICE]},
        )

    async def save(result: Outcome) -> None:
        await asyncio.to_thread(
            copilot_service.finish_message, factory, prepared.principal, prepared, result, request_id
        )

    async def finish() -> dict[str, Any]:
        await save(outcome())
        return {
            "message_id": str(prepared.message_id),
            "scenario": SCENARIO,
            "citation_count": len(state["citations"]),
            "first_token_ms": state["first_token_ms"],
            "coverage": {"requested": 1, "failed": []},
            "answer_source": ANSWER_SOURCE,
            "annotated": False,
            "code_notices": [NOTICE],
        }

    async def abort(code: str) -> None:
        try:
            await save(outcome(failed=True))
        except Exception:  # 최선 노력: 종료 이벤트를 막지 않는다
            pass

    async def disconnected() -> None:
        try:
            await save(outcome(failed=True, note=INTERRUPTED_NOTE))
        except Exception:  # 최선 노력
            pass

    async for chunk in run_stream(
        emitter=emitter,
        run_graph=run_graph,
        finish=finish,
        abort=abort,
        on_disconnect=disconnected,
        started=started,
        total_timeout_s=settings.copilot_stream_timeout_s,
        keepalive_s=settings.copilot_keepalive_s,
    ):
        yield chunk
