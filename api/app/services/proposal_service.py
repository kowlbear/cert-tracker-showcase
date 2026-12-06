"""코파일럿 제안(copilot_proposal) 생성·조회·확인·거절 (AC-AI-03-1·2, 절대 규칙 4).

제안은 pending 행 하나만 만든다. 작업·증적 연결 같은 업무 테이블은 건드리지 않는다.
반영은 사용자가 확인 API(decide_proposal)를 불러야 일어난다. 확인은 세션 주인 또는 admin(C2).

payload 형태(확인 API가 그대로 적용):
- kind=task:
    {"schema": "copilot_proposal.task/v1", "request_id": str,
     "task_create": {"target": <목표 UUID>, "target_control_id": <UUID>, "title": str,
                     "due_date": "YYYY-MM-DD" | null},           # = schemas.tracking.TaskCreate
     "summary": {"target_code", "control_code", "title", "due_date"}}
- kind=evidence_link:
    {"schema": "copilot_proposal.evidence_link/v1", "request_id": str,
     "evidence_id": <증적 UUID>,
     "link_create": {"target_control_ids": [<UUID>]},              # = schemas.evidence.LinkCreate
     "summary": {"evidence_code", "target_code", "control_code"}}
copilot_proposal 에 request_id 컬럼이 없어 payload.request_id 에 둔다
(메시지가 있으면 message_id 도 연결).
expires_at 은 스키마 기본값(생성 + 24시간)을 쓴다(G1 확정).

확인(M9) 정책 — 명세에 없어 정한 것:
- 확인 권한: 세션 주인 또는 회사 admin. viewer 는 자기 세션의 제안이어도 403. 타사·없는 제안 404.
- 만료 기준은 DB 의 트랜잭션 시각(now()). 서버 기준일(COPILOT_TODAY_OVERRIDE)과 무관하다
  (제안 만료는 실제 경과 시간이고, 기준일은 기한 계산용 값이라 가짜 날짜일 수 있다).
- 만료된 pending 은 조회에서 expired 로 보이고, decision 이 오면 expired 로 기록한다(라우터가 410).
- 같은 제안을 다시 결정하면 409(행 잠금 FOR UPDATE 로 동시 요청도 한 번만 반영).
- accept 중 서비스 오류(대상 삭제·이미 연결됨 등)는 예외로 트랜잭션을 되돌려 pending 으로 남는다.
- 반영은 확인자의 권한으로 원래 서비스를 부른다(제안을 통해 권한이 넓어지지 않는다).
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    CertificationTarget,
    Control,
    CopilotProposal,
    CopilotSession,
    EvidenceLink,
    TargetControl,
)
from app.errors import ApiError
from app.schemas.evidence import LinkCreate
from app.schemas.tracking import TaskCreate
from app.services import evidence_service, task_service
from app.services.authz import Principal, ensure_org_role
from app.services.common import audit, get_target_control, iso, resolve_target, sid

# 제안 v1 이 담을 수 있는 필드(도구가 만드는 집합). 그 밖의 필드·형식은 반영하지 않는다.
TASK_CREATE_FIELDS = {"target", "target_control_id", "title", "due_date"}
LINK_CREATE_FIELDS = {"target_control_ids"}

PROPOSAL_KINDS = ("task", "evidence_link")
PROPOSAL_SOURCE = "copilot_proposal"
TASK_SCHEMA = "copilot_proposal.task/v1"
LINK_SCHEMA = "copilot_proposal.evidence_link/v1"
RESULT_TYPES = {"task": "task", "evidence_link": "evidence_link"}


def create_proposal(
    session: Session,
    principal: Principal,
    *,
    copilot_session_id: UUID,
    kind: str,
    payload: dict[str, Any],
    reason: str,
    message_id: UUID | None = None,
) -> dict[str, Any]:
    """pending 제안 한 건. editor 이상, 코파일럿 세션은 호출자 본인의 것이어야 한다."""
    ensure_org_role(principal, "editor")
    if kind not in PROPOSAL_KINDS:
        raise ApiError(422, "validation_error", "제안 종류가 올바르지 않습니다")
    cs = session.get(CopilotSession, copilot_session_id)  # RLS: 타사 세션은 보이지 않는다
    if cs is None or cs.member_id != principal.member_id:
        raise ApiError(403, "forbidden", "이 코파일럿 세션에 제안을 만들 수 없습니다")
    proposal = CopilotProposal(
        organization_id=principal.organization_id,
        session_id=cs.id,
        kind=kind,
        payload=payload,
        reason=reason,
        message_id=message_id,
    )
    session.add(proposal)
    session.flush()
    session.refresh(proposal)  # 서버 기본값(id·status·created_at·expires_at)
    return {
        "proposal_id": str(proposal.id),
        "kind": proposal.kind,
        "status": proposal.status,
        "created_at": iso(proposal.created_at),
        "expires_at": iso(proposal.expires_at),
    }


# ---------- M9: 조회·확인·거절·만료 ----------
def _db_now(session: Session) -> datetime:
    return session.scalar(select(func.now()))  # type: ignore[return-value]


def _load_proposal(
    session: Session, principal: Principal, proposal_id: UUID, *, lock: bool = False
) -> tuple[CopilotProposal, CopilotSession]:
    """viewer 불가(403). 타사·없는 제안 404. 세션 주인 또는 admin 이 아니면 403."""
    ensure_org_role(principal, "editor")
    stmt = select(CopilotProposal).where(CopilotProposal.id == proposal_id)
    if lock:
        stmt = stmt.with_for_update()
    proposal = session.scalars(stmt).first()  # RLS: 타사 제안은 보이지 않는다
    cs = session.get(CopilotSession, proposal.session_id) if proposal else None
    if proposal is None or cs is None:
        raise ApiError(404, "not_found", "제안을 찾을 수 없습니다")
    if cs.member_id != principal.member_id and principal.org_role != "admin":
        raise ApiError(403, "forbidden", "이 제안을 확인할 권한이 없습니다")
    return proposal, cs


def _effective_status(proposal: CopilotProposal, now: datetime) -> str:
    if proposal.status == "pending" and proposal.expires_at <= now:
        return "expired"
    return proposal.status


def _proposal_view(proposal: CopilotProposal, cs: CopilotSession, now: datetime) -> dict[str, Any]:
    payload = proposal.payload or {}
    summary = payload.get("summary") or {}
    return {
        "proposal_id": str(proposal.id),
        "kind": proposal.kind,
        "status": _effective_status(proposal, now),
        "reason": proposal.reason,
        "summary": summary,
        "target_code": summary.get("target_code"),
        "control_code": summary.get("control_code"),
        "evidence_code": summary.get("evidence_code"),
        "session_id": str(proposal.session_id),
        "session_member_id": str(cs.member_id),
        "message_id": sid(proposal.message_id),
        "request_id": payload.get("request_id"),
        "created_at": iso(proposal.created_at),
        "expires_at": iso(proposal.expires_at),
        "decided_by": sid(proposal.decided_by),
        "decided_at": iso(proposal.decided_at),
        "result_id": sid(proposal.result_id),
        "result_type": RESULT_TYPES.get(proposal.kind) if proposal.result_id else None,
    }


def get_proposal(session: Session, principal: Principal, proposal_id: UUID) -> dict[str, Any]:
    proposal, cs = _load_proposal(session, principal, proposal_id)
    return _proposal_view(proposal, cs, _db_now(session))


def list_session_proposals(
    session: Session, principal: Principal, session_id: UUID
) -> dict[str, Any]:
    """내 세션의 확인 대기(pending, 미만료) 제안. 남의 세션·타사 세션은 404."""
    ensure_org_role(principal, "editor")
    cs = session.get(CopilotSession, session_id)
    if cs is None or cs.member_id != principal.member_id:
        raise ApiError(404, "not_found", "코파일럿 세션을 찾을 수 없습니다")
    now = _db_now(session)
    rows = session.scalars(
        select(CopilotProposal)
        .where(CopilotProposal.session_id == cs.id, CopilotProposal.status == "pending")
        .order_by(CopilotProposal.created_at, CopilotProposal.id)
    ).all()
    return {"items": [_proposal_view(p, cs, now) for p in rows if p.expires_at > now]}


def _invalid(message: str) -> ApiError:
    return ApiError(422, "invalid_proposal", message)


def _codes_of(
    session: Session, target_control_id: UUID, expected_target_id: UUID | None
) -> tuple[str, str]:
    """요구사항(target_control)이 가리키는 (목표 코드, 요구사항 코드). 카드 값과 비교한다."""
    tc = get_target_control(session, target_control_id)  # 타사·없는 요구사항은 404
    if expected_target_id is not None and tc.target_id != expected_target_id:
        raise _invalid("요구사항이 제안한 목표의 것이 아닙니다")
    row = session.execute(
        select(CertificationTarget.code, Control.code)
        .select_from(TargetControl)
        .join(CertificationTarget, CertificationTarget.id == TargetControl.target_id)
        .join(Control, Control.id == TargetControl.control_id)
        .where(TargetControl.id == tc.id)
    ).one()
    return row[0], row[1]


def _apply_task(
    session: Session, principal: Principal, proposal: CopilotProposal, extra: dict[str, Any]
) -> UUID:
    payload = proposal.payload or {}
    if payload.get("schema") != TASK_SCHEMA:
        raise _invalid("지원하지 않는 제안 형식입니다")
    raw = payload.get("task_create")
    if not isinstance(raw, dict) or not set(raw) <= TASK_CREATE_FIELDS:
        raise _invalid("제안 내용이 올바르지 않습니다")
    try:
        body = TaskCreate.model_validate(raw)
    except ValidationError as exc:
        raise _invalid("제안 내용이 올바르지 않습니다") from exc
    if body.target_control_id is None:
        raise _invalid("요구사항이 지정되지 않았습니다")
    summary = payload.get("summary") or {}
    target = resolve_target(session, body.target)
    target_code, control_code = _codes_of(session, body.target_control_id, target.id)
    if (
        summary.get("target_code") != target_code
        or summary.get("control_code") != control_code
        or (summary.get("title") or "").strip() != body.title.strip()
        or (summary.get("due_date") or None) != (iso(body.due_date) if body.due_date else None)
    ):
        raise _invalid("확인 카드의 내용과 반영 대상이 달라 반영하지 않았습니다")
    created = task_service.create_task(
        session, principal, body, source=PROPOSAL_SOURCE, audit_extra=extra
    )
    return UUID(created["task_id"])


def _apply_evidence_link(
    session: Session, principal: Principal, proposal: CopilotProposal, extra: dict[str, Any]
) -> UUID:
    payload = proposal.payload or {}
    if payload.get("schema") != LINK_SCHEMA:
        raise _invalid("지원하지 않는 제안 형식입니다")
    raw = payload.get("link_create")
    if not isinstance(raw, dict) or not set(raw) <= LINK_CREATE_FIELDS:
        raise _invalid("제안 내용이 올바르지 않습니다")
    try:
        evidence_id = UUID(str(payload.get("evidence_id")))
        body = LinkCreate.model_validate(raw)
    except (ValidationError, ValueError) as exc:
        raise _invalid("제안 내용이 올바르지 않습니다") from exc
    wanted = list(dict.fromkeys(body.target_control_ids))
    if len(wanted) != 1:
        raise _invalid("연결할 요구사항은 하나여야 합니다")
    summary = payload.get("summary") or {}
    target_code, control_code = _codes_of(session, wanted[0], None)
    evidence = evidence_service.resolve_evidence(session, evidence_id)
    if (
        summary.get("evidence_code") != evidence.code
        or summary.get("target_code") != target_code
        or summary.get("control_code") != control_code
    ):
        raise _invalid("확인 카드의 내용과 반영 대상이 달라 반영하지 않았습니다")
    before = set(
        session.scalars(
            select(EvidenceLink.target_control_id).where(
                EvidenceLink.evidence_id == evidence_id, EvidenceLink.target_control_id.in_(wanted)
            )
        ).all()
    )
    if before >= set(wanted):  # 서비스는 멱등이라 조용히 넘어가지만, 반영된 것이 없으므로 알린다
        raise ApiError(409, "already_linked", "이미 연결되어 있어 새로 반영할 것이 없습니다")
    evidence_service.link_evidence(
        session, principal, evidence_id, body, source=PROPOSAL_SOURCE, audit_extra=extra
    )
    new_id = session.scalars(
        select(EvidenceLink.id)
        .where(
            EvidenceLink.evidence_id == evidence_id,
            EvidenceLink.target_control_id.in_([w for w in wanted if w not in before]),
        )
        .order_by(EvidenceLink.linked_at, EvidenceLink.id)
    ).first()
    if new_id is None:  # 방어: 방금 만든 연결이 보이지 않는다
        raise ApiError(409, "conflict", "연결을 반영하지 못했습니다")
    return new_id


def decide_proposal(
    session: Session, principal: Principal, proposal_id: UUID, decision: str
) -> dict[str, Any]:
    """제안 확인(accept)·거절(reject). 제안 상태와 업무 반영은 같은 트랜잭션에서 함께 커밋된다.

    만료된 제안은 status=expired 로 기록하고 그 조회 결과를 돌려준다(라우터가 410 으로 응답).
    그 밖의 실패는 ApiError 를 던진다(호출자 트랜잭션이 되돌려져 제안은 pending 그대로).
    """
    if decision not in ("accept", "reject"):
        raise ApiError(422, "validation_error", "decision 은 accept 또는 reject 이어야 합니다")
    proposal, cs = _load_proposal(session, principal, proposal_id, lock=True)
    now = _db_now(session)
    if proposal.status != "pending":
        raise ApiError(409, "proposal_already_decided", f"이미 {proposal.status} 상태인 제안입니다")
    if proposal.expires_at <= now:
        proposal.status = "expired"
        proposal.decided_at = now
        session.flush()
        return _proposal_view(proposal, cs, now)
    extra = {"source": PROPOSAL_SOURCE, "proposal_id": str(proposal.id)}
    summary = (proposal.payload or {}).get("summary") or {}
    codes = {
        k: summary.get(k)
        for k in ("target_code", "control_code", "evidence_code")
        if summary.get(k)
    }
    if decision == "reject":
        proposal.status = "rejected"
        audit(
            session,
            principal,
            "copilot.proposal.reject",
            "copilot_proposal",
            proposal.id,
            {**extra, "kind": proposal.kind, **codes},
        )
    else:
        if proposal.kind == "task":
            result_id = _apply_task(session, principal, proposal, extra)
        elif proposal.kind == "evidence_link":
            result_id = _apply_evidence_link(session, principal, proposal, extra)
        else:
            raise _invalid("지원하지 않는 제안 종류입니다")
        proposal.status = "accepted"
        proposal.result_id = result_id
        audit(
            session,
            principal,
            "copilot.proposal.accept",
            "copilot_proposal",
            proposal.id,
            {**extra, "kind": proposal.kind, "result_id": str(result_id), **codes},
        )
    proposal.decided_by = principal.member_id
    proposal.decided_at = now
    session.flush()
    return _proposal_view(proposal, cs, now)
