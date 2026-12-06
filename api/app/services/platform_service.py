"""플랫폼 역할(developer가 operator를 부여·회수). 변경마다 platform_audit_event를 남긴다."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import PlatformAuditEvent, PlatformRole
from app.errors import ApiError
from app.services.authz import Principal, ensure_platform_role


def active_roles(session: Session, email: str) -> tuple[str, ...]:
    rows = session.scalars(
        select(PlatformRole.role).where(
            func.lower(PlatformRole.email) == email.lower(), PlatformRole.revoked_at.is_(None)
        )
    )
    return tuple(sorted(set(rows)))


def _audit(
    session: Session, actor: Principal, action: str, object_id: str, payload: dict[str, Any]
) -> None:
    session.add(
        PlatformAuditEvent(
            actor_email=actor.subject,
            actor_role="developer",
            action=action,
            object_type="platform_role",
            object_id=object_id,
            payload=payload,
        )
    )


def grant_operator(session: Session, actor: Principal, email: str) -> dict[str, Any]:
    ensure_platform_role(actor, "developer")
    email = email.strip().lower()
    if "operator" in active_roles(session, email):
        raise ApiError(409, "conflict", "이미 operator 권한이 있습니다")
    row = PlatformRole(email=email, role="operator", granted_by=actor.subject)
    session.add(row)
    session.flush()
    _audit(session, actor, "platform_role.grant", str(row.id), {"email": email, "role": "operator"})
    return {"id": str(row.id), "email": email, "role": "operator"}


def revoke_operator(session: Session, actor: Principal, email: str) -> dict[str, Any]:
    ensure_platform_role(actor, "developer")
    email = email.strip().lower()
    rows = session.scalars(
        select(PlatformRole).where(
            func.lower(PlatformRole.email) == email,
            PlatformRole.role == "operator",
            PlatformRole.revoked_at.is_(None),
        )
    ).all()
    if not rows:
        raise ApiError(404, "not_found", "해당 operator 권한이 없습니다")
    for row in rows:
        row.revoked_at = func.now()
        _audit(
            session,
            actor,
            "platform_role.revoke",
            str(row.id),
            {"email": email, "role": "operator"},
        )
    session.flush()
    return {"email": email, "role": "operator", "revoked": len(rows)}
