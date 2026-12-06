"""DB Entra 인증 방식의 계약 테스트(B3): 앱 ID 역할 -> `SET ROLE app_user`.

실제 PostgreSQL을 쓴다. Entra 토큰 대신 임시 로그인 역할의 비밀번호를 "토큰"으로 넘긴다. 검증하는 것은
연결 직후 역할 전환과 RLS 적용, 전환 실패·권한 과다 시 연결 거부(fail closed)이다.
Azure Database for PostgreSQL이 Entra 토큰을 받는지는 실제 서버에서만 확인된다(미검증).
"""

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool

from app.config import Settings
from app.db.session import (
    DbRoleError,
    entra_database_url,
    install_entra_auth,
)
from tests.db.conftest import DEMO, HOST, OTHER, OWNER, PORT, make_engine

APP_ID_ROLE = "test_id_api_b3"
APP_ID_INHERIT = "test_id_inh_b3"  # GRANT app_user TO <관리 ID> 기본 형태(INHERIT)
GREEDY_ROLE = "test_id_greedy_b3"
BYPASS_LOGIN = "test_id_bypass_b3"  # 로그인 역할 자체가 BYPASSRLS
OWNING_LOGIN = "test_id_owning_b3"  # 로그인 역할이 public 테이블을 소유
OWNER_ROLE = "test_owner_role_b3"  # 테이블 소유자 역할
MEMBER_LOGIN = "test_id_member_b3"  # 소유자 역할의 멤버(NOINHERIT 라도 SET ROLE 가능)
OWNED_TABLES = ("test_owned_login_b3", "test_owned_by_role_b3")
LOGINS = (APP_ID_ROLE, APP_ID_INHERIT, BYPASS_LOGIN, OWNING_LOGIN, MEMBER_LOGIN)
PASSWORD = "tok-" + uuid.uuid4().hex  # 실행마다 새로 만드는 임시 값


@pytest.fixture(scope="module")
def roles(test_db: str) -> Iterator[None]:
    """앱 ID 역할(app_user 의 멤버, 상속 안 함), 그리고 BYPASSRLS 를 가진 위험한 역할."""
    stmts = [
        f"CREATE ROLE \"{APP_ID_ROLE}\" LOGIN PASSWORD '{PASSWORD}' NOINHERIT",
        f"CREATE ROLE \"{APP_ID_INHERIT}\" LOGIN PASSWORD '{PASSWORD}' INHERIT",
        f"CREATE ROLE \"{BYPASS_LOGIN}\" LOGIN PASSWORD '{PASSWORD}' BYPASSRLS",
        f"CREATE ROLE \"{OWNING_LOGIN}\" LOGIN PASSWORD '{PASSWORD}'",
        f"CREATE ROLE \"{MEMBER_LOGIN}\" LOGIN PASSWORD '{PASSWORD}' NOINHERIT",
        f'CREATE ROLE "{OWNER_ROLE}" NOLOGIN',
        f'GRANT "{OWNER_ROLE}" TO "{MEMBER_LOGIN}"',
        f'CREATE TABLE public."{OWNED_TABLES[0]}" (id int)',
        f'ALTER TABLE public."{OWNED_TABLES[0]}" OWNER TO "{OWNING_LOGIN}"',
        f'CREATE TABLE public."{OWNED_TABLES[1]}" (id int)',
        f'ALTER TABLE public."{OWNED_TABLES[1]}" OWNER TO "{OWNER_ROLE}"',
        f'CREATE ROLE "{GREEDY_ROLE}" NOLOGIN BYPASSRLS',
        f'GRANT "{GREEDY_ROLE}" TO "{APP_ID_ROLE}"',
    ] + [f'GRANT app_user TO "{login}"' for login in LOGINS]
    # 템플릿 복제 테스트가 막히지 않도록 이 모듈이 연 엔진은 모듈이 끝날 때 닫는다
    owner_engine = make_engine(OWNER, test_db)
    with owner_engine.begin() as conn:
        for sql in stmts:
            conn.execute(text(sql))
    try:
        yield
    finally:
        with owner_engine.begin() as conn:
            for table in OWNED_TABLES:
                conn.execute(text(f'DROP TABLE IF EXISTS public."{table}"'))
            for login in LOGINS:
                conn.execute(text(f'REVOKE app_user FROM "{login}"'))
            for name in (*LOGINS, OWNER_ROLE, GREEDY_ROLE):
                conn.execute(text(f'DROP ROLE IF EXISTS "{name}"'))
        owner_engine.dispose()


def entra_engine(
    test_db: str,
    role: str,
    tokens: list[str] | None = None,
    *,
    pooled: bool = False,
    login: str = APP_ID_ROLE,
) -> Engine:
    url = URL.create("postgresql+psycopg", username=login, host=HOST, port=PORT, database=test_db)
    if pooled:
        engine = create_engine(url, pool_size=1, max_overflow=0)
    else:
        engine = create_engine(url, poolclass=NullPool)

    def provider() -> str:
        if tokens is not None:
            tokens.append("issued")
        return PASSWORD

    install_entra_auth(engine, provider, role)
    return engine


@pytest.mark.parametrize("login", [APP_ID_ROLE, APP_ID_INHERIT], ids=["noinherit", "inherit"])
def test_connection_runs_as_app_user_with_rls(test_db: str, roles: None, login: str) -> None:
    tokens: list[str] = []
    engine = entra_engine(test_db, "app_user", tokens, login=login)
    with engine.connect() as c:
        row = c.execute(text("SELECT current_user, session_user")).one()
        assert (row[0], row[1]) == ("app_user", login)
        # RLS 적용: 회사 컨텍스트가 없으면 0건, 걸면 그 회사만
        assert c.execute(text("SELECT count(*) FROM member")).scalar() == 0
        c.execute(text("SELECT set_config('app.current_org', :o, true)"), {"o": str(DEMO)})
        assert c.execute(text("SELECT count(*) FROM member")).scalar() > 0
        assert (
            c.execute(
                text("SELECT count(*) FROM member WHERE organization_id=:o"), {"o": str(OTHER)}
            ).scalar()
            == 0
        )
        # 테이블 소유자가 아니므로 스키마를 바꿀 수 없다
        with pytest.raises(Exception, match="must be owner|permission denied"):
            c.execute(text("ALTER TABLE member DISABLE ROW LEVEL SECURITY"))
    assert tokens == ["issued"]  # 새 연결마다 토큰을 새로 받는다
    engine.dispose()


@pytest.mark.parametrize("login", [APP_ID_ROLE, APP_ID_INHERIT], ids=["noinherit", "inherit"])
def test_role_survives_rollback_and_pool_reuse(test_db: str, roles: None, login: str) -> None:
    engine = entra_engine(test_db, "app_user", pooled=True, login=login)
    for _ in range(3):
        with engine.connect() as c:
            with pytest.raises(Exception):  # noqa: B017, PT011
                c.execute(text("SELECT 1/0"))
            c.rollback()
            assert c.execute(text("SELECT current_user")).scalar() == "app_user"
    engine.dispose()


def test_role_switch_failure_refuses_connection(test_db: str, roles: None) -> None:
    """멤버가 아닌 역할(예: 마이그레이션 계정)로는 전환되지 않고 연결이 거부된다."""
    engine = entra_engine(test_db, "migrator")
    with pytest.raises(Exception, match="permission denied|role"):
        engine.connect()
    engine.dispose()


def test_overprivileged_role_is_rejected(test_db: str, roles: None) -> None:
    """전환한 역할이 BYPASSRLS 면 RLS 가 무력하므로 연결을 쓰지 않는다."""
    engine = entra_engine(test_db, GREEDY_ROLE)
    with pytest.raises(DbRoleError):
        engine.connect()
    engine.dispose()


@pytest.mark.parametrize(
    "login",
    [BYPASS_LOGIN, OWNING_LOGIN, MEMBER_LOGIN],
    ids=["session_user_bypassrls", "session_user_owns_table", "session_user_member_of_owner"],
)
def test_unsafe_login_role_is_rejected_even_after_switch_to_app_user(
    test_db: str, roles: None, login: str
) -> None:
    """전환한 역할이 app_user 라도 로그인 역할이 RLS 를 우회할 수 있으면 연결을 쓰지 않는다."""
    engine = entra_engine(test_db, "app_user", login=login)
    with pytest.raises(DbRoleError):
        engine.connect()
    engine.dispose()


def test_invalid_role_name_rejected_at_install() -> None:
    engine = create_engine("postgresql+psycopg://u@h/db", poolclass=NullPool)
    with pytest.raises(DbRoleError):
        install_entra_auth(engine, lambda: "t", 'app_user"; --')


def test_entra_url_has_no_password_and_requires_tls() -> None:
    url = entra_database_url(
        Settings(
            db_auth_mode="entra",
            db_host="pg-x.postgres.database.azure.com",
            db_name="tracker",
            db_user="id-api-x",
        )
    )
    assert url.password is None and url.username == "id-api-x"
    assert url.query["sslmode"] == "require" and url.database == "tracker"
