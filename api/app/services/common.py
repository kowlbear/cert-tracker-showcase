"""서비스 공용: 감사 기록(추가만), 업무 코드·UUID 해석, 숫자 변환. 회사 격리는 RLS가 맡는다."""

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, CertificationTarget, Member, Product, TargetControl
from app.errors import ApiError
from app.services.authz import Principal


def audit(
    session: Session,
    principal: Principal,
    action: str,
    object_type: str,
    object_id: UUID | None,
    payload: dict[str, Any] | None = None,
) -> None:
    """같은 트랜잭션에 audit_event를 추가한다(수정·삭제 경로는 없다)."""
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_kind="member",
            actor_member_id=principal.member_id,
            action=action,
            object_type=object_type,
            object_id=object_id,
            payload=payload or {},
        )
    )


def not_found(what: str) -> ApiError:
    return ApiError(404, "not_found", f"{what}을(를) 찾을 수 없습니다")


def as_uuid(ref: str | UUID) -> UUID | None:
    if isinstance(ref, UUID):
        return ref
    try:
        return UUID(str(ref))
    except ValueError:
        return None


def resolve_target(session: Session, ref: str | UUID) -> CertificationTarget:
    """UUID 또는 업무 코드(T-...)로 목표를 찾는다. 타사 목표는 RLS 때문에 없는 것과 같다(404)."""
    uid = as_uuid(ref)
    stmt = select(CertificationTarget)
    stmt = stmt.where(CertificationTarget.id == uid if uid else CertificationTarget.code == ref)
    target = session.scalars(stmt).first()
    if target is None:
        raise not_found("인증 목표")
    return target


def resolve_product(session: Session, ref: str | UUID) -> Product:
    uid = as_uuid(ref)
    stmt = select(Product).where(Product.id == uid if uid else Product.code == ref)
    product = session.scalars(stmt).first()
    if product is None:
        raise not_found("제품")
    return product


def get_target_control(session: Session, target_control_id: UUID) -> TargetControl:
    tc = session.get(TargetControl, target_control_id)
    if tc is None:
        raise not_found("요구사항")
    return tc


def ensure_member_in_org(session: Session, member_id: UUID) -> None:
    """담당자는 같은 회사 구성원이어야 한다(RLS로 타사 구성원은 보이지 않는다)."""
    if session.get(Member, member_id) is None:
        raise ApiError(404, "not_found", "구성원을 찾을 수 없습니다")


def num(value: Decimal | int | None) -> float | int | None:
    """뷰의 numeric을 JSON 숫자로. 값 자체는 바꾸지 않는다(재계산 아님)."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return value


def iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def sid(value: UUID | None) -> str | None:
    return str(value) if value is not None else None
