"""코파일럿 제안 확인·조회와 답변 피드백 (M9, phase0-kit 3장).

제안은 사용자가 decision 을 불러야만 반영된다. 로직은 services/proposal_service·feedback_service.
본문에 회사·사용자 식별자를 받지 않는다(모르는 필드는 422).
"""

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.deps import org_db, require_role
from app.errors import error_response
from app.schemas.copilot import DecisionBody, FeedbackBody
from app.services import feedback_service, proposal_service
from app.services.authz import Principal

router = APIRouter(prefix="/api/v1/copilot", tags=["copilot"])


@router.get("/proposals/{proposal_id}")
def get_proposal(
    proposal_id: UUID,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return proposal_service.get_proposal(session, principal, proposal_id)


@router.post("/proposals/{proposal_id}/decision", response_model=None)
def decide(
    proposal_id: UUID,
    body: DecisionBody,
    request: Request,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any] | JSONResponse:
    result = proposal_service.decide_proposal(session, principal, proposal_id, body.decision)
    if result["status"] == "expired":
        # 오류를 던지면 트랜잭션이 되돌려져 expired 기록이 사라진다. 응답으로 돌려 커밋한다.
        return error_response(
            request, 410, "proposal_expired", "제안이 만료되어 반영하지 않았습니다"
        )
    return result


@router.get("/sessions/{session_id}/proposals")
def list_session_proposals(
    session_id: UUID,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return proposal_service.list_session_proposals(session, principal, session_id)


@router.post("/messages/{message_id}/feedback")
def post_feedback(
    message_id: UUID,
    body: FeedbackBody,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return feedback_service.save_feedback(session, principal, message_id, body)


@router.get("/feedback")
def list_feedback(
    days: int = Query(feedback_service.DEFAULT_DAYS, ge=1, le=90),
    rating: Literal["up", "down"] | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    principal: Principal = Depends(require_role("admin")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return feedback_service.list_feedback(
        session, principal, days=days, rating=rating, limit=limit, offset=offset
    )
