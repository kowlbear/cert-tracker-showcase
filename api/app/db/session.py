"""DB 세션과 회사 컨텍스트.

규칙(CLAUDE.md 절대 규칙 2):
- 앱의 모든 DB 접근은 app_user 연결(settings.database_url)이다. 마이그레이션 계정은 여기서 쓰지 않는다.
- 트랜잭션마다, 첫 쿼리 전에 app.current_org를 건다(set_config의 is_local=true = SET LOCAL). 값은 바인드 파라미터.
- 회사 ID는 호출자가 검증된 토큰에서 꺼내 넘긴다(M3). 요청 본문·모델 출력에서 받지 않는다.
"""

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any
from uuid import UUID

from fastapi import Depends
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings

SessionFactory = sessionmaker[Session]
NIL_ORG = UUID(int=0)  # 어떤 회사도 아님(로그인 전 세션용)


def create_db_engine(url: str, *, pool_size: int = 5, max_overflow: int = 5) -> Engine:
    return create_engine(url, pool_size=pool_size, max_overflow=max_overflow, pool_pre_ping=True)


def create_session_factory(engine: Engine) -> SessionFactory:
    return sessionmaker(engine, expire_on_commit=False)


# Azure Database for PostgreSQL의 Entra 토큰 범위(미확인: 문서 기억 기준, 실제 서버에서 확인 필요)
PG_ENTRA_SCOPE = "https://ossrdbms-aad.database.windows.net/.default"
_ROLE_NAME = re.compile(r"^[a-z_][a-z0-9_$-]{0,62}$")


class DbRoleError(RuntimeError):
    """연결 직후 역할 전환·권한 점검 실패. 연결을 쓰지 않는다(fail closed)."""


def entra_database_url(settings: Settings) -> URL:
    """비밀번호 없는 접속 주소. 비밀번호 자리에는 연결마다 Entra 토큰이 들어간다."""
    return URL.create(
        "postgresql+psycopg",
        username=settings.db_user,
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
        query={"sslmode": settings.db_sslmode},
    )


# 연결 직후 점검(전환 뒤). 하나라도 true 면 연결을 닫는다(fail closed).
# RLS 는 FORCE 가 아니어서 테이블 소유자와 BYPASSRLS·슈퍼유저는 정책을 우회한다.
#  1) 전환한 역할(current_user) 또는 로그인 역할(session_user)이 슈퍼유저·BYPASSRLS
#  2) 둘 중 하나가 public 스키마 relation 의 소유자
#  3) 둘 중 하나가 어떤 소유자 역할의 멤버(pg_has_role MEMBER: INHERIT 여부와 무관하게 멤버십만 본다).
#     소유자 역할로 SET ROLE 할 수 있으면 우회 가능하다. app_user 의 멤버인 것 자체는 정상이다
#     (app_user 는 relation 을 소유하지 않으므로 이 조건에 걸리지 않는다)
_ROLE_CHECK_SQL = """
SELECT
  current_user,
  EXISTS (SELECT 1 FROM pg_roles r
          WHERE r.rolname IN (current_user, session_user) AND (r.rolsuper OR r.rolbypassrls)),
  EXISTS (SELECT 1 FROM pg_class c JOIN pg_roles o ON o.oid = c.relowner
          WHERE c.relnamespace = 'public'::regnamespace
            AND o.rolname IN (current_user, session_user)),
  EXISTS (SELECT 1 FROM pg_class c
          WHERE c.relnamespace = 'public'::regnamespace
            AND (pg_has_role(session_user, c.relowner, 'MEMBER')
                 OR pg_has_role(current_user, c.relowner, 'MEMBER')))
"""


def install_entra_auth(engine: Engine, token_provider: Callable[[], str], role: str) -> None:
    """DB 관리 ID 인증: 새 연결마다 토큰을 비밀번호로 쓰고, 연결 직후 `SET ROLE <role>`.

    앱 ID(DB_USER)는 app_user 의 멤버일 뿐이고 모든 쿼리는 전환된 app_user 로 실행되어 RLS가 적용된다.
    전환 뒤 current_user 가 role 인지, 슈퍼유저·BYPASSRLS·테이블 소유자·소유자 역할의 멤버가
    아닌지(_ROLE_CHECK_SQL) 점검하고 아니면 연결을 버린다.
    (SET ROLE 은 세션 수준이라 풀 반환 시의 rollback 에 지워지지 않도록 바로 커밋한다.)
    """
    if not _ROLE_NAME.match(role):
        raise DbRoleError("역할 이름 형식이 올바르지 않습니다")

    @event.listens_for(engine, "do_connect")
    def _inject_token(dialect: Any, conn_rec: Any, cargs: Any, cparams: dict[str, Any]) -> None:
        cparams["password"] = token_provider()

    @event.listens_for(engine, "connect")
    def _switch_role(dbapi_conn: Any, conn_rec: Any) -> None:
        cur = dbapi_conn.cursor()
        try:
            cur.execute(f'SET ROLE "{role}"')
            cur.execute(_ROLE_CHECK_SQL)
            row = cur.fetchone()
            if row is None or row[0] != role or any(row[1:]):
                raise DbRoleError(
                    "DB 역할이 기대와 다릅니다(app_user·비슈퍼유저·BYPASSRLS 아님·"
                    "테이블 소유자 아님·소유자 역할의 멤버 아님)"
                )
            dbapi_conn.commit()
        except Exception:
            dbapi_conn.rollback()
            dbapi_conn.close()
            raise
        finally:
            cur.close()


def build_entra_token_provider(settings: Settings, credential: Any = None) -> Callable[[], str]:
    if credential is None:
        from app.adapters.azure_identity import managed_identity_credential

        credential = managed_identity_credential(settings)
    return lambda: str(credential.get_token(PG_ENTRA_SCOPE).token)  # SDK가 만료 전까지 캐시한다


def create_engine_from_settings(settings: Settings, credential: Any = None) -> Engine:
    """DB_AUTH_MODE=password: DATABASE_URL(app_user). entra: 관리 ID 토큰 + SET ROLE app_user."""
    if settings.db_auth_mode == "entra":
        engine = create_engine(
            entra_database_url(settings),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_pre_ping=True,
            pool_recycle=1800,  # 토큰이 연결 시점에만 쓰이므로 길게 산 연결을 정기적으로 새로 연다
        )
        install_entra_auth(
            engine, build_entra_token_provider(settings, credential), settings.db_role
        )
        return engine
    return create_db_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )


@lru_cache
def get_session_factory() -> SessionFactory:
    """설정의 DB 접속(app_user)으로 만든 팩토리. FastAPI에서는 dependency_overrides로 교체할 수 있다."""
    return create_session_factory(create_engine_from_settings(get_settings()))


def set_org_context(session: Session, org_id: UUID) -> None:
    """현재 트랜잭션에만 회사 컨텍스트를 건다(트랜잭션이 끝나면 풀림)."""
    session.execute(
        text("SELECT set_config('app.current_org', :org, true)"), {"org": str(UUID(str(org_id)))}
    )


@contextmanager
def org_session(org_id: UUID, factory: SessionFactory | None = None) -> Iterator[Session]:
    """트랜잭션을 시작하고 곧바로 회사 컨텍스트를 건다. 정상 종료는 커밋, 예외는 롤백."""
    with (factory or get_session_factory()).begin() as session:
        set_org_context(session, org_id)
        yield session


def make_org_db_dependency(
    org_id_provider: Callable[..., UUID],
) -> Callable[..., Iterator[Session]]:
    """FastAPI 의존성을 만든다. org_id_provider는 인증된 토큰에서 회사 ID를 꺼내는 의존성(M3)."""

    def dependency(
        org_id: UUID = Depends(org_id_provider),
        factory: SessionFactory = Depends(get_session_factory),
    ) -> Iterator[Session]:
        with org_session(org_id, factory) as session:
            yield session

    return dependency


@contextmanager
def login_session(factory: SessionFactory | None = None) -> Iterator[Session]:
    """회사 미정 컨텍스트(로그인·초대 수락·플랫폼 계정) 전용. 회사 데이터 테이블은 RLS로 0건이다.

    resolve_membership·플랫폼 테이블(platform_role 등) 외에는 쓰지 않는다.
    """
    with (factory or get_session_factory()).begin() as session:
        # 풀에서 재사용된 연결은 app.current_org가 빈 문자열로 남아 RLS의 ::uuid 변환이 오류가 된다.
        # nil UUID를 트랜잭션 로컬로 걸어 회사 테이블 조회가 오류가 아니라 0건이 되게 한다.
        set_org_context(session, NIL_ORG)
        yield session


def resolve_membership(
    session: Session, email: str, *, include_pending: bool = False
) -> list[tuple[UUID, str]]:
    """이메일의 (회사 ID, 역할) 목록. RLS 예외 함수 resolve_membership(SECURITY DEFINER)를 부른다."""
    rows = session.execute(
        text("SELECT organization_id, org_role FROM resolve_membership(:email, :pending)"),
        {"email": email, "pending": include_pending},
    )
    return [(r.organization_id, r.org_role) for r in rows]
