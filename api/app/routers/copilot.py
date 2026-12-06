"""코파일럿 세션·메시지(SSE) — phase0-kit 3장 copilot 경로, AC-AI-01-1·2.

로직은 services/copilot_service.py(저장)와 app/copilot/runner.py(그래프·스트림).
- 세션은 본인 것만(남의 세션·타사 세션은 404). viewer 도 질문할 수 있다.
- 본문에 회사·사용자 식별자를 받지 않는다(모르는 필드는 422). 회사는 토큰, 역할은 DB 에서.
- 404·401 같은 오류는 스트림을 열기 전에 일반 오류 봉투로 돌려준다.
"""

import asyncio
import time
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.config import Settings
from app.copilot.gateway import GatewayClient, get_gateway
from app.copilot.runner import stream_answer
from app.copilot.sse import SSE_HEADERS
from app.copilot.view import MessageCreate, SessionCreate
from app.db.session import SessionFactory, get_session_factory
from app.deps import get_principal, get_settings_dep, org_db, require_role
from app.observability import copilot_tracer
from app.services import copilot_service
from app.services.authz import Principal

router = APIRouter(prefix="/api/v1/copilot", tags=["copilot"])


@router.post("/sessions", status_code=201)
def create_session(
    body: SessionCreate | None = None,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return copilot_service.create_session(session, principal, body.view if body else None)


@router.post(
    "/sessions/{session_id}/messages",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def post_message(
    session_id: UUID,
    body: MessageCreate,
    request: Request,
    principal: Principal = Depends(get_principal),
    factory: SessionFactory = Depends(get_session_factory),
    gateway: GatewayClient = Depends(get_gateway),
    settings: Settings = Depends(get_settings_dep),
) -> StreamingResponse:
    started = time.monotonic()
    request_id = getattr(request.state, "request_id", "")
    prepared = await asyncio.to_thread(
        copilot_service.prepare_message,
        factory, principal, session_id, body.question, body.view, request_id,
    )  # fmt: skip
    stream = stream_answer(
        settings=settings,
        prepared=prepared,
        gateway=gateway,
        factory=factory,
        request_id=request_id,
        tracer=copilot_tracer(request.app),
        started=started,
    )
    return StreamingResponse(stream, media_type="text/event-stream", headers=SSE_HEADERS)
