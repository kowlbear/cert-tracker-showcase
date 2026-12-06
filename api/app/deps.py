"""요청 의존성. 순서: 요청 ID(미들웨어) -> 인증(get_principal) -> 회사 컨텍스트(org_db).

회사 ID는 검증된 토큰에서만 꺼낸다. 요청 본문·쿼리·헤더에서 받는 경로는 없다.
DB 의존성은 scope="function"으로 쓴다: 핸들러가 끝나면 응답을 보내기 전에 커밋·롤백된다.
"""

from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.adapters.auth import AuthAdapter, unauthorized
from app.adapters.mail import Mailer
from app.config import Settings, server_today
from app.db.session import (
    SessionFactory,
    get_session_factory,
    login_session,
    make_org_db_dependency,
    org_session,
)
from app.logging_ctx import set_member_id
from app.services.authz import Principal, ensure_org_role, ensure_platform_role
from app.services.member_service import load_current_principal
from app.services.platform_service import active_roles


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_auth(request: Request) -> AuthAdapter:
    return request.app.state.auth


def get_mailer(request: Request) -> Mailer:
    return request.app.state.mailer


def get_principal(request: Request, auth: AuthAdapter = Depends(get_auth)) -> Principal:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise unauthorized()
    principal = Principal.from_claims(auth.authenticate(token.strip()))
    set_member_id(principal.subject if principal.kind == "member" else None)
    return principal


def token_org_id(principal: Principal = Depends(get_principal)) -> UUID:
    """회사 ID는 검증된 토큰에서만 온다(플랫폼 계정은 403)."""
    return principal.organization_id


org_db = make_org_db_dependency(token_org_id)


def require_role(minimum: str) -> Callable[..., Principal]:
    """회사 역할이 minimum 이상(admin > editor > viewer).

    이미 열린 회사 트랜잭션에서 member 행을 다시 읽어, 행이 없거나 미가입이면 401,
    권한은 토큰이 아니라 DB의 현재 역할로 검사한다(강등·삭제가 즉시 반영).
    """

    def dependency(
        principal: Principal = Depends(get_principal),
        session: Session = Depends(org_db, scope="function"),
    ) -> Principal:
        current = load_current_principal(session, principal)
        ensure_org_role(current, minimum)
        return current

    return dependency


def platform_db(factory: SessionFactory = Depends(get_session_factory)) -> Iterator[Session]:
    """플랫폼 계정용 세션: 회사 컨텍스트 없음(nil). platform_role·platform_audit_event만 쓴다."""
    with login_session(factory) as session:
        yield session


def require_platform_role(role: str) -> Callable[..., Principal]:
    """플랫폼 역할은 요청마다 DB의 유효 역할로 다시 확인한다(회수가 즉시 반영)."""

    def dependency(
        principal: Principal = Depends(get_principal),
        session: Session = Depends(platform_db, scope="function"),
    ) -> Principal:
        if principal.kind == "platform":
            principal = replace(
                principal, platform_roles=frozenset(active_roles(session, principal.subject))
            )
        ensure_platform_role(principal, role)
        return principal

    return dependency


def reader_db(
    principal: Principal = Depends(get_principal),
    factory: SessionFactory = Depends(get_session_factory),
) -> Iterator[tuple[Principal, Session]]:
    """카탈로그·기준선 읽기용: 회사 구성원(회사 컨텍스트)과 플랫폼 계정을 모두 받는다.

    어느 쪽이든 현재 역할은 요청마다 DB에서 다시 읽는다.
    """
    if principal.kind == "platform":
        with login_session(factory) as session:
            roles = frozenset(active_roles(session, principal.subject))
            yield replace(principal, platform_roles=roles), session
        return
    with org_session(principal.organization_id, factory) as session:
        yield load_current_principal(session, principal), session


def today_dep(settings: Settings = Depends(get_settings_dep)) -> date:
    """기한 계산의 기준일(서버 결정). 요청에서 받지 않는다."""
    return server_today(settings)
