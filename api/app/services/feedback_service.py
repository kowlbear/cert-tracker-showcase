"""코파일럿 답변 피드백(좋아요·싫어요·사유)과 회사 admin 주간 검토 목록 (AC-AI-06-1, roadmap R1).

정책(명세에 없어 정한 것):
- 자기 세션의 답변(assistant) 메시지에만 남길 수 있다. 남의 세션·타사 메시지·없는 메시지는 404,
  사용자 질문·도구 메시지는 422(not_assistant_message).
- 같은 (메시지, 구성원)에 다시 보내면 갱신한다(유일 제약이 없어 어드바이저리 락으로 직렬화).
  갱신하면 created_at 을 지금으로 바꿔 "마지막 평가 시각"으로 쓴다(기간 필터 기준).
- 사유는 500자까지(공백만이면 없음). 이름·이메일을 걸러내지 않는다 — 사유는 admin 화면에만 가고
  모델·감사 payload 에는 들어가지 않는다.
- 검토 목록은 회사 admin 만, 자기 회사만(RLS + 명시 조건). 싫어요 우선, 그다음 최신순.
- 질문·답변 본문의 {{member:UUID}} 토큰은 그대로 둔다(치환은 화면).
"""

from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.models import CopilotFeedback, CopilotMessage, CopilotSession
from app.errors import ApiError
from app.schemas.copilot import FeedbackBody
from app.services.authz import Principal, ensure_org_role
from app.services.common import iso, sid

RATING_VALUE = {"up": 1, "down": -1}
RATING_NAME = {1: "up", -1: "down"}
DEFAULT_DAYS = 7


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "답변을 찾을 수 없습니다")


def save_feedback(
    session: Session, principal: Principal, message_id: UUID, body: FeedbackBody
) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")
    member_id = principal.member_id
    msg = session.get(CopilotMessage, message_id)  # RLS: 타사 메시지는 보이지 않는다
    cs = session.get(CopilotSession, msg.session_id) if msg else None
    if msg is None or cs is None or cs.member_id != member_id:
        raise _not_found()
    if msg.role != "assistant":
        raise ApiError(422, "not_assistant_message", "답변 메시지에만 피드백을 남길 수 있습니다")
    reason = (body.reason or "").strip() or None
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"copilot_feedback:{message_id}:{member_id}"},
    )
    row = session.scalars(
        select(CopilotFeedback).where(
            CopilotFeedback.message_id == message_id, CopilotFeedback.member_id == member_id
        )
    ).first()
    updated = row is not None
    if row is None:
        row = CopilotFeedback(
            organization_id=principal.organization_id,
            message_id=message_id,
            member_id=member_id,
            rating=RATING_VALUE[body.rating],
            reason=reason,
        )
        session.add(row)
    else:
        row.rating = RATING_VALUE[body.rating]
        row.reason = reason
        row.created_at = func.now()
    session.flush()
    session.refresh(row)
    return {
        "feedback_id": str(row.id),
        "message_id": str(message_id),
        "rating": body.rating,
        "reason": row.reason,
        "updated": updated,
        "created_at": iso(row.created_at),
    }


def _question_for(session: Session, answer: CopilotMessage) -> str | None:
    """같은 요청 ID 의 사용자 메시지, 없으면 그 앞의 마지막 사용자 메시지."""
    stmt = select(CopilotMessage.content).where(
        CopilotMessage.session_id == answer.session_id, CopilotMessage.role == "user"
    )
    if answer.request_id:
        found = session.scalars(stmt.where(CopilotMessage.request_id == answer.request_id)).first()
        if found is not None:
            return found
    return session.scalars(
        stmt.where(CopilotMessage.created_at <= answer.created_at)
        .order_by(CopilotMessage.created_at.desc(), CopilotMessage.id.desc())
        .limit(1)
    ).first()


def list_feedback(
    session: Session,
    principal: Principal,
    *,
    days: int = DEFAULT_DAYS,
    rating: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """회사 admin 의 주간 검토 목록. 자기 회사만, 싫어요 우선."""
    ensure_org_role(principal, "admin")
    since = func.now() - func.make_interval(0, 0, 0, days)
    where = [
        CopilotFeedback.organization_id == principal.organization_id,
        CopilotFeedback.created_at >= since,
    ]
    if rating is not None:
        where.append(CopilotFeedback.rating == RATING_VALUE[rating])
    counts = dict(
        session.execute(
            select(CopilotFeedback.rating, func.count())
            .where(
                CopilotFeedback.organization_id == principal.organization_id,
                CopilotFeedback.created_at >= since,
            )
            .group_by(CopilotFeedback.rating)
        ).all()
    )
    total = session.scalar(select(func.count()).select_from(CopilotFeedback).where(*where)) or 0
    rows = session.execute(
        select(CopilotFeedback, CopilotMessage)
        .join(CopilotMessage, CopilotMessage.id == CopilotFeedback.message_id)
        .where(*where)
        .order_by(CopilotFeedback.rating, CopilotFeedback.created_at.desc(), CopilotFeedback.id)
        .limit(limit)
        .offset(offset)
    ).all()
    items = []
    for fb, msg in rows:
        meta = ((msg.tool_args or {}).get("answer") or {}) if msg.role == "assistant" else {}
        items.append(
            {
                "feedback_id": str(fb.id),
                "message_id": str(msg.id),
                "session_id": str(msg.session_id),
                "rating": RATING_NAME[fb.rating],
                "reason": fb.reason,
                "member_id": sid(fb.member_id),
                "created_at": iso(fb.created_at),
                "request_id": msg.request_id,
                "scenario": msg.scenario,
                "answer_source": meta.get("answer_source"),
                "question": _question_for(session, msg),
                "answer": msg.content,
            }
        )
    return {
        "days": days,
        "total": total,
        "up_count": counts.get(1, 0),
        "down_count": counts.get(-1, 0),
        "items": items,
    }
