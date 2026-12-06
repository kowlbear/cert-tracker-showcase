"""진척·갭·기한·대시보드 조회. 진척 숫자는 v_target_progress / v_target_group_progress에서만 읽는다.

기한의 기준일("오늘")은 호출자가 today 파라미터로 넘긴다(서버 결정). DB의 CURRENT_DATE 금지.
사람은 member_id로만 돌려준다(이름·이메일은 화면이 /members로 치환).
"""

from datetime import date, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    CertificationTarget,
    Control,
    Evidence,
    EvidenceLink,
    EvidenceVersion,
    Product,
    TargetControl,
    Task,
)
from app.errors import ApiError
from app.services.authz import Principal, ensure_org_role
from app.services.common import iso, num, resolve_target, sid
from app.services.target_service import standard_label
from app.services.views import v_target_group_progress, v_target_progress

DEFAULT_WINDOW_DAYS = 14
MAX_WINDOW_DAYS = 180


def _gap_predicate():
    """뷰 v_target_progress.gap_count가 세는 행과 같은 조건(목록용 필터). 개수는 뷰에서만 읽는다."""
    return and_(
        TargetControl.applicable.is_(True),
        or_(
            TargetControl.status != "done",
            func.coalesce(TargetControl.level_achieved, 0)
            < func.coalesce(TargetControl.level_target, 0),
        ),
    )


def get_target_progress(session: Session, principal: Principal, ref: str | UUID) -> dict[str, Any]:
    """목표 하나의 진척·갭·그룹별 진척·SL/ML 매트릭스."""
    ensure_org_role(principal, "viewer")
    target = resolve_target(session, ref)
    p = v_target_progress
    head = session.execute(select(p).where(p.c.target_id == target.id)).one()
    g = v_target_group_progress
    groups = session.execute(select(g).where(g.c.target_id == target.id)).all()
    meta = {
        gc: (lt, so)
        for gc, lt, so in session.execute(
            select(Control.group_code, func.min(Control.level_type), func.min(Control.sort_order))
            .join(TargetControl, TargetControl.control_id == Control.id)
            .where(TargetControl.target_id == target.id)
            .group_by(Control.group_code)
        )
    }
    groups = sorted(groups, key=lambda r: (meta.get(r.group_code, ("", 0))[1], r.group_code))
    group_items = [
        {
            "group_code": r.group_code,
            "group_name": r.group_name_ko,
            "total": num(r.total),
            "done": num(r.done),
            "excluded": num(r.excluded),
            "progress_pct": num(r.progress_pct),
            "level_target": num(r.level_target),
            "level_achieved": num(r.level_achieved),
        }
        for r in groups
    ]
    kind = "SL" if target.standard.endswith("-4-2") else "ML"
    return {
        "target_id": str(target.id),
        "target_code": target.code,
        "name": target.name,
        "standard": target.standard,
        "scheme": target.scheme,
        "target_level": target.target_level,
        "total": num(head.total),
        "done": num(head.done),
        "progress_pct": num(head.progress_pct),
        "gap_count": num(head.gap_count),
        "groups": group_items,
        "matrix": {
            "kind": kind,
            "rows": [
                {
                    "group_code": r["group_code"],
                    "group_name": r["group_name"],
                    "level_target": r["level_target"],
                    "level_achieved": r["level_achieved"],
                }
                for r in group_items
            ],
        },
    }


def evidence_counts():
    linked = (
        select(func.count())
        .select_from(EvidenceLink)
        .where(EvidenceLink.target_control_id == TargetControl.id)
        .correlate(TargetControl)
        .scalar_subquery()
    )
    approved = (
        select(func.count())
        .select_from(EvidenceLink)
        .join(Evidence, Evidence.id == EvidenceLink.evidence_id)
        .join(
            EvidenceVersion,
            and_(
                EvidenceVersion.evidence_id == Evidence.id,
                EvidenceVersion.version == Evidence.current_version,
            ),
        )
        .where(
            EvidenceLink.target_control_id == TargetControl.id,
            EvidenceVersion.approval_status == "approved",
        )
        .correlate(TargetControl)
        .scalar_subquery()
    )
    return linked, approved


def target_control_view(
    tc: TargetControl, control: Control, target_code: str, linked: int, approved: int
) -> dict[str, Any]:
    if tc.exclusion_approved_by is not None:
        state = "excluded"
    elif tc.exclusion_requested_by is not None:
        state = "requested"
    else:
        state = None
    return {
        "target_control_id": str(tc.id),
        "target_id": str(tc.target_id),
        "target_code": target_code,
        "control_code": control.code,
        "group_code": control.group_code,
        "title_ko": control.title_ko,
        "status": tc.status,
        "applicable": tc.applicable,
        "exclusion_state": state,
        "exclusion_reason": tc.exclusion_reason,
        "owner_member_id": sid(tc.owner_member_id),
        "due_date": iso(tc.due_date),
        "level_target": num(tc.level_target),
        "level_achieved": num(tc.level_achieved),
        "linked_evidence_count": linked,
        "approved_evidence_count": approved,
    }


def list_target_controls(
    session: Session,
    principal: Principal,
    ref: str | UUID,
    *,
    group_code: str | None = None,
    status: str | None = None,
    gap_only: bool = False,
    limit: int = 500,
    offset: int = 0,
) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")
    target = resolve_target(session, ref)
    linked, approved = evidence_counts()
    stmt = (
        select(TargetControl, Control, linked.label("linked"), approved.label("approved"))
        .join(Control, Control.id == TargetControl.control_id)
        .where(TargetControl.target_id == target.id)
    )
    if group_code:
        stmt = stmt.where(Control.group_code == group_code)
    if status:
        stmt = stmt.where(TargetControl.status == status)
    if gap_only:
        stmt = stmt.where(_gap_predicate())
    total = session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = session.execute(
        stmt.order_by(Control.group_code, Control.sort_order, Control.code)
        .limit(limit)
        .offset(offset)
    ).all()
    return {
        "target_id": str(target.id),
        "target_code": target.code,
        "total": total,
        "items": [target_control_view(tc, c, target.code, ln, ap) for tc, c, ln, ap in rows],
    }


def list_gaps(
    session: Session,
    principal: Principal,
    ref: str | UUID,
    *,
    group_code: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """갭 목록(코파일럿 list_gaps 도구가 그대로 쓴다). 갭 수는 뷰의 gap_count다."""
    if not 1 <= limit <= 50:
        raise ApiError(422, "validation_error", "limit은 1~50입니다")
    data = list_target_controls(
        session, principal, ref, group_code=group_code, gap_only=True, limit=limit
    )
    head = session.execute(
        select(v_target_progress.c.gap_count).where(
            v_target_progress.c.target_id == UUID(data["target_id"])
        )
    ).scalar_one()
    return {
        "target_id": data["target_id"],
        "target_code": data["target_code"],
        "gap_count": num(head),
        "gaps": data["items"],
    }


# ---------- 기한 ----------
def list_deadlines(
    session: Session,
    principal: Principal,
    *,
    today: date,
    days: int = DEFAULT_WINDOW_DAYS,
    target_ref: str | UUID | None = None,
) -> dict[str, Any]:
    """today ~ today+days(포함) 안에 기한이 오는 미완료 요구사항·작업. today는 호출자가 정한다."""
    ensure_org_role(principal, "viewer")
    if not 1 <= days <= MAX_WINDOW_DAYS:
        raise ApiError(422, "validation_error", f"days는 1~{MAX_WINDOW_DAYS}입니다")
    end = today + timedelta(days=days)
    target = resolve_target(session, target_ref) if target_ref else None
    tc_stmt = (
        select(TargetControl, Control, CertificationTarget.code)
        .join(Control, Control.id == TargetControl.control_id)
        .join(CertificationTarget, CertificationTarget.id == TargetControl.target_id)
        .where(
            TargetControl.applicable.is_(True),
            TargetControl.status != "done",
            TargetControl.due_date >= today,
            TargetControl.due_date <= end,
        )
    )
    task_stmt = (
        select(Task, CertificationTarget.code, Control.code)
        .join(CertificationTarget, CertificationTarget.id == Task.target_id)
        .outerjoin(TargetControl, TargetControl.id == Task.target_control_id)
        .outerjoin(Control, Control.id == TargetControl.control_id)
        .where(Task.done_at.is_(None), Task.due_date >= today, Task.due_date <= end)
    )
    if target is not None:
        tc_stmt = tc_stmt.where(TargetControl.target_id == target.id)
        task_stmt = task_stmt.where(Task.target_id == target.id)
    items: list[dict[str, Any]] = []
    for tc, control, tcode in session.execute(tc_stmt):
        items.append(
            {
                "kind": "target_control",
                "id": str(tc.id),
                "title": control.title_ko,
                "control_code": control.code,
                "target_id": str(tc.target_id),
                "target_code": tcode,
                "due_date": iso(tc.due_date),
                "status": tc.status,
                "owner_member_id": sid(tc.owner_member_id),
            }
        )
    for task, tcode, ccode in session.execute(task_stmt):
        items.append(
            {
                "kind": "task",
                "id": str(task.id),
                "title": task.title,
                "control_code": ccode,
                "target_id": str(task.target_id),
                "target_code": tcode,
                "due_date": iso(task.due_date),
                "status": "in_progress"
                if task.start_date and task.start_date <= today
                else "not_started",
                "owner_member_id": sid(task.assignee_member_id),
            }
        )
    items.sort(key=lambda i: (i["due_date"], i["target_code"], i["control_code"] or "", i["id"]))
    return {"today": today.isoformat(), "days": days, "items": items}


# ---------- 대시보드 ----------
def get_overview(
    session: Session, principal: Principal, *, today: date, days: int = DEFAULT_WINDOW_DAYS
) -> dict[str, Any]:
    """회사 요약: 목표별 진척·갭(v_target_progress), 기한 임박 수, 승인 대기 수."""
    ensure_org_role(principal, "viewer")
    p = v_target_progress
    rows = session.execute(
        select(
            CertificationTarget,
            Product.code,
            Product.name,
            p.c.total,
            p.c.done,
            p.c.progress_pct,
            p.c.gap_count,
        )
        .join(p, p.c.target_id == CertificationTarget.id)
        .outerjoin(Product, Product.id == CertificationTarget.product_id)
        .order_by(CertificationTarget.code)
    ).all()
    deadlines = list_deadlines(session, principal, today=today, days=days)["items"]
    due: dict[str, int] = {}
    for item in deadlines:
        due[item["target_id"]] = due.get(item["target_id"], 0) + 1
    pending_rows = session.execute(
        select(TargetControl.target_id, func.count(func.distinct(EvidenceVersion.id)))
        .join(EvidenceLink, EvidenceLink.target_control_id == TargetControl.id)
        .join(EvidenceVersion, EvidenceVersion.evidence_id == EvidenceLink.evidence_id)
        .where(EvidenceVersion.approval_status == "pending")
        .group_by(TargetControl.target_id)
    ).all()
    pending = {tid: n for tid, n in pending_rows}
    total_pending = (
        session.scalar(
            select(func.count())
            .select_from(EvidenceVersion)
            .where(EvidenceVersion.approval_status == "pending")
        )
        or 0
    )
    pending_exclusions = (
        session.scalar(
            select(func.count())
            .select_from(TargetControl)
            .where(
                TargetControl.exclusion_requested_by.is_not(None),
                TargetControl.exclusion_approved_by.is_(None),
            )
        )
        or 0
    )
    targets = [
        {
            "target_id": str(t.id),
            "target_code": t.code,
            "name": t.name,
            "product_code": pcode,
            "product_name": pname,
            "standard": standard_label(t.standard),
            "scheme": t.scheme,
            "target_level": t.target_level,
            "status": t.status,
            "total": num(total),
            "done": num(done),
            "progress_pct": num(pct),
            "gap_count": num(gap),
            "due_soon_count": due.get(str(t.id), 0),
            "pending_approval_count": pending.get(t.id, 0),
            "valid_until": iso(t.valid_until),
        }
        for t, pcode, pname, total, done, pct, gap in rows
    ]
    return {
        "today": today.isoformat(),
        "deadline_window_days": days,
        "targets": targets,
        "due_soon": deadlines,
        "pending_approval_count": total_pending,
        "pending_exclusion_count": pending_exclusions,
    }
