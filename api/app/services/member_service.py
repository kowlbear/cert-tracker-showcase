"""구성원 조회·초대. 초대 = joined_at이 비어 있는 member 행(스키마에 별도 초대 테이블이 없다)."""

import logging
from dataclasses import replace
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adapters.auth import AuthAdapter, unauthorized
from app.adapters.mail import Mailer, MailError
from app.config import Settings
from app.db.models import AuditEvent, Member, Organization
from app.db.session import SessionFactory, org_session
from app.errors import ApiError
from app.services.authz import Principal, ensure_org_role

logger = logging.getLogger("app.members")
ORG_ROLES = ("admin", "editor", "viewer")
PENDING_NAME = "초대 대기"  # 수락 전에는 이메일 일부도 노출하지 않는다


def _view(m: Member, *, with_email: bool) -> dict[str, Any]:
    data: dict[str, Any] = {
        "member_id": str(m.id),
        "display_name": m.display_name,
        "org_role": m.org_role,
        "status": "active" if m.joined_at else "pending",
    }
    if with_email:
        data["email"] = m.email
    return data


def _current_member(session: Session, principal: Principal) -> Member:
    member = session.get(Member, principal.member_id)
    if member is None or member.joined_at is None:
        raise unauthorized()
    return member


def load_current_principal(session: Session, principal: Principal) -> Principal:
    """회사 트랜잭션 안에서 member 행을 다시 읽어 현재 역할을 반영한 Principal을 돌려준다."""
    member = _current_member(session, principal)
    return replace(principal, org_role=member.org_role)


def get_me(session: Session, principal: Principal) -> dict[str, Any]:
    member = _current_member(session, principal)  # /me가 보여 주는 역할 = 권한 검사에 쓰는 역할
    org = session.get(Organization, member.organization_id)
    return {
        "kind": "member",
        "member_id": str(member.id),
        "display_name": member.display_name,
        "org_role": member.org_role,
        "organization": {"id": str(member.organization_id), "name": org.name if org else ""},
    }


def list_members(session: Session, principal: Principal) -> list[dict[str, Any]]:
    ensure_org_role(principal, "viewer")
    admin = principal.org_role == "admin"
    rows = session.scalars(select(Member).order_by(Member.invited_at, Member.id)).all()
    return [_view(m, with_email=admin) for m in rows]


def get_member(session: Session, principal: Principal, member_id: UUID) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")
    member = session.get(Member, member_id)  # RLS: 타사 구성원은 보이지 않는다
    if member is None:
        raise ApiError(404, "not_found", "구성원을 찾을 수 없습니다")
    return _view(member, with_email=principal.org_role == "admin")


def invite_member(
    factory: SessionFactory,
    principal: Principal,
    *,
    email: str,
    org_role: str,
    auth: AuthAdapter,
    mailer: Mailer,
    settings: Settings,
) -> dict[str, Any]:
    """대기 중 초대(member 행)를 만들고 커밋한 뒤 초대 메일을 보낸다. 회사는 토큰의 회사다."""
    ensure_org_role(principal, "admin")
    if org_role not in ORG_ROLES:
        raise ApiError(422, "validation_error", "역할은 admin, editor, viewer 중 하나입니다")
    email = email.strip().lower()
    org_id = principal.organization_id
    with org_session(org_id, factory) as session:
        existing = session.scalar(select(Member).where(func.lower(Member.email) == email))
        if existing is not None and existing.joined_at is not None:
            raise ApiError(409, "conflict", "이미 이 회사의 구성원입니다")
        if existing is None:
            member = Member(
                organization_id=org_id,
                email=email,
                display_name=PENDING_NAME,
                org_role=org_role,
            )
            session.add(member)
            session.flush()
        else:  # 대기 중 초대 재발송: 역할을 새 값으로 갱신
            member = existing
            member.org_role = org_role
            member.invited_at = func.now()
        session.add(
            AuditEvent(
                organization_id=org_id,
                actor_kind="member",
                actor_member_id=principal.member_id,
                action="member.invite",
                object_type="member",
                object_id=member.id,
                payload={"org_role": org_role},
            )
        )
        member_id = member.id
    token = auth.sign_invite(email, org_id, member_id)
    link = f"{settings.app_base_url.rstrip('/')}/invite?token={token}"
    try:
        mailer.send(
            email,
            "[인증 트래커] 회사 초대",
            f"인증 트래커에 초대되었습니다. 아래 링크에서 초대를 수락하세요.\n\n{link}\n",
        )
    except MailError:
        # 초대 행은 이미 커밋됐다. 주소·원인 문자열은 로그에 남기지 않고 member_id만 남긴다.
        logger.warning("invitation mail failed", extra={"member_id": str(member_id)})
        raise ApiError(
            502, "mail_send_failed", "초대는 만들어졌습니다. 다시 요청하면 메일을 재발송합니다"
        ) from None
    logger.info("invitation sent", extra={"member_id": str(member_id)})
    return {"member_id": str(member_id), "org_role": org_role, "status": "pending"}
