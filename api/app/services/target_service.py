"""인증 목표: 생성(기준선 요구사항 자동 전개)·조회·인증기관/번호/유효기간 갱신."""

from typing import Any
from uuid import UUID

from sqlalchemy import func, insert, literal, select
from sqlalchemy.orm import Session, aliased

from app.db.models import CertificationTarget, Product, Profile, ProfileControl, TargetControl
from app.errors import ApiError
from app.schemas.tracking import TargetCreate, TargetPatch
from app.services.authz import Principal, ensure_org_role
from app.services.common import audit, iso, not_found, num, resolve_product, resolve_target, sid
from app.services.scheme_rules import (
    RULES_VERSION,
    Prereq,
    check_prerequisite,
    check_target,
    target_issues,
)
from app.services.views import v_target_progress

_Pre = aliased(CertificationTarget)  # 선행 목표 조인용


def standard_label(standard: str) -> str:
    """IEC62443-4-2 -> 4-2 (도구 반환 형식)"""
    return standard.replace("IEC62443-", "")


def _select_with_progress():
    p = v_target_progress
    return (
        select(
            CertificationTarget,
            Product.code.label("product_code"),
            Product.name.label("product_name"),
            p.c.total,
            p.c.done,
            p.c.progress_pct,
            p.c.gap_count,
            _Pre.code.label("pre_code"),
            _Pre.scheme.label("pre_scheme"),
            _Pre.standard.label("pre_standard"),
        )
        .join(p, p.c.target_id == CertificationTarget.id)
        .outerjoin(Product, Product.id == CertificationTarget.product_id)
        .outerjoin(_Pre, _Pre.id == CertificationTarget.prerequisite_target_id)
    )


def _prereq(target: CertificationTarget | None) -> Prereq | None:
    if target is None:
        return None
    return Prereq(code=target.code, scheme=target.scheme, standard=target.standard)


def _view(row: Any) -> dict[str, Any]:
    t: CertificationTarget = row[0]
    pre = (
        Prereq(code=row.pre_code, scheme=row.pre_scheme, standard=row.pre_standard)
        if row.pre_code
        else None
    )
    return {
        "target_id": str(t.id),
        "target_code": t.code,
        "name": t.name,
        "product_id": sid(t.product_id),
        "product_code": row.product_code,
        "product_name": row.product_name,
        "profile_id": str(t.profile_id),
        "standard": t.standard,
        "standard_label": standard_label(t.standard),
        "scheme": t.scheme,
        "target_level": t.target_level,
        "status": t.status,
        "cert_body": t.cert_body,
        "cert_no": t.cert_no,
        "valid_until": iso(t.valid_until),
        "created_at": iso(t.created_at),
        "total": num(row.total),
        "done": num(row.done),
        "progress_pct": num(row.progress_pct),
        "gap_count": num(row.gap_count),
        "prerequisite_target_id": sid(t.prerequisite_target_id),
        "prerequisite_target_code": row.pre_code,
        # 지금 규칙에 맞지 않는 점(규칙이 바뀌기 전에 만든 목표 등). 거부하지 않고 알린다
        "rule_issues": target_issues(t.scheme, t.standard, t.target_level, pre),
    }


def list_targets(session: Session, principal: Principal) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")
    rows = session.execute(_select_with_progress().order_by(CertificationTarget.code)).all()
    return {"items": [_view(r) for r in rows]}


def get_target(session: Session, principal: Principal, ref: str | UUID) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")
    target = resolve_target(session, ref)
    row = session.execute(_select_with_progress().where(CertificationTarget.id == target.id)).one()
    return _view(row)


def create_target(session: Session, principal: Principal, body: TargetCreate) -> dict[str, Any]:
    """게시된 기준선의 요구사항을 모두 target_control로 펼친다(진척 0.0%, 갭 = 요구사항 수)."""
    ensure_org_role(principal, "admin")
    code = body.code.strip()
    if session.scalars(select(CertificationTarget).where(CertificationTarget.code == code)).first():
        raise ApiError(409, "conflict", f"이미 있는 목표 코드입니다: {code}")
    profile = session.get(Profile, body.profile_id)
    if profile is None or profile.published_at is None or profile.kind != "cert_baseline":
        raise not_found("기준선")
    level = body.target_level if body.target_level is not None else profile.target_level
    if level is None:
        raise ApiError(422, "validation_error", "target_level이 필요합니다")
    check_target(body.scheme, profile.standard, level)  # 스킴·표준·수준 조합 (ADR-016)
    pre = resolve_target(session, body.prerequisite) if body.prerequisite else None
    check_prerequisite(body.scheme, profile.standard, _prereq(pre))
    product = resolve_product(session, body.product) if body.product else None
    org_id = principal.organization_id
    target = CertificationTarget(
        organization_id=org_id,
        code=code,
        name=(body.name or code).strip(),
        product_id=product.id if product else None,
        profile_id=profile.id,
        standard=profile.standard,
        scheme=body.scheme,
        target_level=level,
        cert_body=body.cert_body,
        prerequisite_target_id=pre.id if pre else None,
    )
    session.add(target)
    session.flush()
    session.execute(
        insert(TargetControl).from_select(
            ["organization_id", "target_id", "control_id", "level_target", "level_achieved"],
            select(
                literal(org_id),
                literal(target.id),
                ProfileControl.control_id,
                literal(level),
                literal(1),  # demo_seed.sql 전개 로직과 같다: level_achieved 1
            ).where(ProfileControl.profile_id == profile.id),
        )
    )
    count = (
        session.scalar(
            select(func.count())
            .select_from(TargetControl)
            .where(TargetControl.target_id == target.id)
        )
        or 0
    )
    audit(
        session,
        principal,
        "target.create",
        "certification_target",
        target.id,
        {
            "target_code": code,
            "profile_id": str(profile.id),
            "controls": count,
            "scheme": body.scheme,
            "prerequisite": pre.code if pre else None,
            "rules_version": RULES_VERSION,
        },
    )
    data = get_target(session, principal, target.id)
    data["control_count"] = count
    return data


def update_target(
    session: Session, principal: Principal, ref: str | UUID, body: TargetPatch
) -> dict[str, Any]:
    ensure_org_role(principal, "admin")
    target = resolve_target(session, ref)
    changes = body.model_dump(exclude_unset=True)
    # 검사는 값을 바꾸기 전에 모두 끝낸다(일부만 반영되는 경로를 없앤다)
    for field in ("name", "status"):  # NOT NULL 컬럼에 null을 넣지 못하게
        if field in changes and changes[field] is None:
            raise ApiError(422, "validation_error", f"{field}은(는) 비울 수 없습니다")
    diff: dict[str, Any] = {}
    if "prerequisite" in changes:
        ref_value = changes.pop("prerequisite")
        pre = resolve_target(session, ref_value) if ref_value else None
        if pre is not None and pre.id == target.id:
            raise ApiError(422, "prerequisite_invalid", "자기 자신을 선행 목표로 둘 수 없습니다")
        check_prerequisite(target.scheme, target.standard, _prereq(pre))
        new_id = pre.id if pre else None
        if new_id != target.prerequisite_target_id:
            old = (
                session.get(CertificationTarget, target.prerequisite_target_id)
                if target.prerequisite_target_id
                else None
            )
            diff["prerequisite"] = [old.code if old else None, pre.code if pre else None]
            target.prerequisite_target_id = new_id
    for field, value in changes.items():
        old = getattr(target, field)
        if old != value:
            diff[field] = [
                iso(old) if hasattr(old, "isoformat") else old,
                iso(value) if hasattr(value, "isoformat") else value,
            ]
            setattr(target, field, value)
    if diff:
        session.flush()
        audit(
            session,
            principal,
            "target.update",
            "certification_target",
            target.id,
            {"target_code": target.code, "changes": diff, "rules_version": RULES_VERSION},
        )
    return get_target(session, principal, target.id)
