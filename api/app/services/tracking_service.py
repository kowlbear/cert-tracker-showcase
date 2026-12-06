"""요구사항(target_control) 조회·수정·삭제와 제외(요청→승인/반려).

변경마다 같은 트랜잭션에 audit_event를 추가한다(추가만). `excluded`는 제외 경로로만 간다.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import CertificationTarget, Control, TargetControl
from app.errors import ApiError
from app.schemas.tracking import ExclusionAction, TargetControlPatch
from app.services.authz import Principal, ensure_org_role
from app.services.common import audit, ensure_member_in_org, get_target_control, iso
from app.services.progress_service import evidence_counts, target_control_view
from app.services.scheme_rules import RULES_VERSION, check_exclusion

SETTABLE_STATUSES = ("not_started", "in_progress", "done")


def _view(session: Session, tc_id: UUID) -> dict[str, Any]:
    linked, approved = evidence_counts()
    row = session.execute(
        select(
            TargetControl,
            Control,
            CertificationTarget.code,
            linked.label("linked"),
            approved.label("approved"),
        )
        .join(Control, Control.id == TargetControl.control_id)
        .join(CertificationTarget, CertificationTarget.id == TargetControl.target_id)
        .where(TargetControl.id == tc_id)
    ).one()
    tc, control, tcode, ln, ap = row
    session.refresh(tc)
    view = target_control_view(tc, control, tcode, ln, ap)
    view["exclusion_basis"] = tc.exclusion_basis  # 상세·제외 응답에만 (목록 뷰는 그대로)
    return view


def get_target_control_detail(
    session: Session, principal: Principal, target_control_id: UUID
) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")
    tc = get_target_control(session, target_control_id)
    return _view(session, tc.id)


def _codes(session: Session, tc: TargetControl) -> dict[str, str]:
    control_code, target_code = session.execute(
        select(Control.code, CertificationTarget.code)
        .select_from(TargetControl)
        .join(Control, Control.id == TargetControl.control_id)
        .join(CertificationTarget, CertificationTarget.id == TargetControl.target_id)
        .where(TargetControl.id == tc.id)
    ).one()
    return {"target_code": target_code, "control_code": control_code}


def update_target_control(
    session: Session, principal: Principal, target_control_id: UUID, body: TargetControlPatch
) -> dict[str, Any]:
    ensure_org_role(principal, "editor")
    tc = get_target_control(session, target_control_id)
    changes = body.model_dump(exclude_unset=True)
    if "status" in changes:
        if changes["status"] == "excluded":
            raise ApiError(
                422, "excluded_not_settable", "제외는 exclusion 요청·승인 경로로만 할 수 있습니다"
            )
        if changes["status"] not in SETTABLE_STATUSES:
            raise ApiError(
                422, "validation_error", f"status는 {', '.join(SETTABLE_STATUSES)} 중 하나입니다"
            )
    if tc.status == "excluded" or not tc.applicable:
        raise ApiError(409, "excluded", "제외된 요구사항은 수정할 수 없습니다")
    if changes.get("owner_member_id") is not None:
        ensure_member_in_org(session, changes["owner_member_id"])
    if changes.get("status", "") is None:
        raise ApiError(422, "validation_error", "status는 비울 수 없습니다")
    if changes.get("status") == "done" and "level_achieved" not in changes:
        # 완료 처리하면 목표 수준을 달성한 것으로 본다(시드와 같은 규칙).
        # 다르게 하려면 level_achieved를 함께 보낸다.
        target = changes.get("level_target", tc.level_target)
        if target is not None and (tc.level_achieved or 0) < target:
            changes["level_achieved"] = target
    diff: dict[str, Any] = {}
    for field, value in changes.items():
        old = getattr(tc, field)
        if old != value:
            diff[field] = [_plain(old), _plain(value)]
            setattr(tc, field, value)
    if diff:
        tc.updated_at = func.now()
        session.flush()
        audit(
            session,
            principal,
            "target_control.update",
            "target_control",
            tc.id,
            {**_codes(session, tc), "changes": diff},
        )
    return _view(session, tc.id)


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, int | str | bool):
        return value
    if hasattr(value, "isoformat"):
        return iso(value)
    return str(value)


def decide_exclusion(
    session: Session, principal: Principal, target_control_id: UUID, body: ExclusionAction
) -> dict[str, Any]:
    """제외 요청(editor 이상)·승인/반려(admin). 사유 필수, 요청자와 같은 admin도 승인 가능(R1)."""
    ensure_org_role(principal, "editor" if body.action == "request" else "admin")
    tc = get_target_control(session, target_control_id)
    reason = body.reason.strip()
    if not reason:
        raise ApiError(422, "reason_required", "제외 사유를 입력해야 합니다")
    member_id = principal.member_id
    payload = {**_codes(session, tc), "reason": reason}
    pending = tc.exclusion_requested_by is not None and tc.exclusion_approved_by is None
    if body.action == "request":
        if tc.status == "excluded" or not tc.applicable:
            raise ApiError(409, "excluded", "이미 제외된 요구사항입니다")
        if pending:
            raise ApiError(409, "already_requested", "이미 제외 요청이 있습니다")
        scheme = session.scalar(
            select(CertificationTarget.scheme).where(CertificationTarget.id == tc.target_id)
        )
        check_exclusion(scheme or "", body.basis)
        tc.exclusion_reason = reason
        tc.exclusion_requested_by = member_id
        tc.exclusion_basis = body.basis
        payload["basis"] = body.basis
        payload["rules_version"] = RULES_VERSION
        action = "exclusion.request"
    else:
        if not pending:
            raise ApiError(409, "no_pending_request", "처리할 제외 요청이 없습니다")
        payload["requested_by"] = str(tc.exclusion_requested_by)
        payload["request_reason"] = tc.exclusion_reason
        payload["basis"] = tc.exclusion_basis
        if body.action == "approve":
            payload["previous_status"] = tc.status
            tc.applicable = False
            tc.status = "excluded"
            tc.exclusion_approved_by = member_id
            action = "exclusion.approve"
        else:
            tc.exclusion_reason = None
            tc.exclusion_requested_by = None
            tc.exclusion_basis = None
            action = "exclusion.reject"
    session.flush()
    audit(session, principal, action, "target_control", tc.id, payload)
    return _view(session, tc.id)
