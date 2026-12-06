"""로그인(dev·entra)·초대 수락. 회사 결정은 resolve_membership(SECURITY DEFINER)만 쓴다."""

from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update

from app.adapters.auth import AuthAdapter, EntraAuthAdapter, unauthorized
from app.config import Settings
from app.db.models import AuditEvent, Member
from app.db.session import SessionFactory, login_session, org_session, resolve_membership
from app.errors import ApiError
from app.services.platform_service import active_roles


def _token_response(token: str, settings: Settings, **extra: Any) -> dict[str, Any]:
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": settings.session_ttl_minutes * 60,
        **extra,
    }


def _ensure_mode(settings: Settings, mode: str) -> None:
    """서비스 계층의 두 번째 방어선: 라우터가 모드를 검사하지만 서비스도 한 번 더 본다."""
    if settings.auth_mode != mode:
        raise ApiError(404, "not_found", f"AUTH_MODE={mode}에서만 쓸 수 있습니다")


def _entra(auth: AuthAdapter) -> EntraAuthAdapter:
    if not isinstance(auth, EntraAuthAdapter):
        raise ApiError(404, "not_found", "AUTH_MODE=entra에서만 쓸 수 있습니다")
    return auth


def _login_by_email(
    factory: SessionFactory,
    auth: AuthAdapter,
    settings: Settings,
    email: str,
    organization_id: UUID | None,
    *,
    reveal_candidates: bool,
) -> dict[str, Any]:
    """이메일로 회사·역할을 resolve_membership으로 정해 앱 세션을 발급한다(dev·entra 공통).

    한 이메일이 여러 회사에 속하면 organization_id로 그중 하나를 고르게 한다.
    organization_id는 후보 선택용일 뿐, 후보에 없으면 거부하므로 회사를 정하지 못한다.
    """
    with login_session(factory) as session:
        found = resolve_membership(session, email)
    if organization_id is not None:
        found = [f for f in found if f[0] == organization_id]
    if not found:
        raise unauthorized("로그인할 수 없습니다")
    if len(found) > 1:
        # dev 전용: 후보 회사를 드러낸다(이메일을 증명하지 않으므로 entra에서는 쓰지 않는다).
        hint = (
            ": " + ", ".join(sorted(str(o) for o, _ in found))
            if reveal_candidates
            else ". 로그인 때 organization_id를 함께 보내세요"
        )
        raise ApiError(
            409,
            "organization_selection_required",
            f"여러 회사에 속해 있습니다. organization_id로 선택하세요{hint}",
        )
    org_id, org_role = found[0]
    with org_session(org_id, factory) as session:
        member_id = session.scalar(
            select(Member.id).where(
                func.lower(Member.email) == email.strip().lower(), Member.joined_at.is_not(None)
            )
        )
    if member_id is None:
        raise unauthorized("로그인할 수 없습니다")
    token = auth.issue_member_session(member_id, org_id, org_role)
    return _token_response(
        token, settings, member_id=str(member_id), organization_id=str(org_id), org_role=org_role
    )


def _platform_session(
    factory: SessionFactory, auth: AuthAdapter, settings: Settings, email: str
) -> dict[str, Any]:
    with login_session(factory) as session:  # 플랫폼 계정은 회사 컨텍스트가 없다
        roles = active_roles(session, email)
    if not roles:
        raise unauthorized("로그인할 수 없습니다")
    token = auth.issue_platform_session(email, roles)
    return _token_response(token, settings, platform_roles=list(roles))


def dev_login(
    factory: SessionFactory,
    auth: AuthAdapter,
    settings: Settings,
    email: str,
    organization_id: UUID | None = None,
) -> dict[str, Any]:
    _ensure_mode(settings, "dev")
    return _login_by_email(factory, auth, settings, email, organization_id, reveal_candidates=True)


def dev_login_platform(
    factory: SessionFactory, auth: AuthAdapter, settings: Settings, email: str
) -> dict[str, Any]:
    _ensure_mode(settings, "dev")
    return _platform_session(factory, auth, settings, email)


def entra_login(
    factory: SessionFactory,
    auth: AuthAdapter,
    settings: Settings,
    id_token: str,
    organization_id: UUID | None = None,
) -> dict[str, Any]:
    """Entra 토큰을 검증해 얻은 이메일로 회사 구성원 세션을 발급한다.

    가입된(joined) 구성원만 로그인된다. 초대받지 않은 이메일은 다른 실패와 같은 401이다.

    신원을 `email` 하나에 묶는 전제와 후속(tid+oid 고정)은 ExternalIdentity 독스트링 참고.
    """
    _ensure_mode(settings, "entra")
    identity = _entra(auth).verify_external_token(id_token)
    return _login_by_email(
        factory, auth, settings, identity.email, organization_id, reveal_candidates=False
    )


def entra_login_platform(
    factory: SessionFactory, auth: AuthAdapter, settings: Settings, id_token: str
) -> dict[str, Any]:
    """플랫폼 계정(developer·operator): 회사 없는 별도 경로. 역할은 platform_role 표가 정한다."""
    _ensure_mode(settings, "entra")
    identity = _entra(auth).verify_external_token(id_token)
    return _platform_session(factory, auth, settings, identity.email)


def accept_invitation(
    factory: SessionFactory,
    auth: AuthAdapter,
    settings: Settings,
    invite_token: str,
    display_name: str | None = None,
    id_token: str | None = None,
) -> dict[str, Any]:
    """서명된 초대 토큰으로 수락한다. 회사는 resolve_membership 결과와 토큰이 일치할 때만 정한다.

    entra 모드는 초대받은 이메일 본인임을 Entra 토큰(id_token)으로 증명해야 한다: 초대 토큰의
    이메일과 같지 않으면 거부한다(메일 링크만으로는 수락되지 않는다).
    """
    invite = auth.verify_invite(invite_token)
    if settings.auth_mode == "entra":
        if not id_token:
            raise unauthorized("로그인이 필요합니다")
        if _entra(auth).verify_external_token(id_token).email != invite.email.lower():
            raise unauthorized("유효하지 않은 초대 링크입니다")
    with login_session(factory) as session:
        pending = resolve_membership(session, invite.email, include_pending=True)
    match = [role for org, role in pending if org == invite.org_id]
    if not match:
        raise unauthorized("유효하지 않은 초대 링크입니다")
    values: dict[str, Any] = {"joined_at": func.now()}
    if display_name and display_name.strip():
        values["display_name"] = display_name.strip()
    with org_session(invite.org_id, factory) as session:
        done = session.execute(
            update(Member)
            .where(
                Member.id == invite.member_id,
                func.lower(Member.email) == invite.email,
                Member.joined_at.is_(None),
            )
            .values(**values)
            .returning(Member.org_role)
        ).first()
        if done is None:
            raise ApiError(409, "conflict", "이미 수락했거나 취소된 초대입니다")
        session.add(
            AuditEvent(
                organization_id=invite.org_id,
                actor_kind="member",
                actor_member_id=invite.member_id,
                action="member.join",
                object_type="member",
                object_id=invite.member_id,
                payload={},
            )
        )
        org_role = done.org_role
    token = auth.issue_member_session(invite.member_id, invite.org_id, org_role)
    return _token_response(
        token,
        settings,
        member_id=str(invite.member_id),
        organization_id=str(invite.org_id),
        org_role=org_role,
    )
