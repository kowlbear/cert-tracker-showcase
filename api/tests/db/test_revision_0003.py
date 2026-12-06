"""세 번째 리비전: RLS 정책의 빈 문자열 처리(nullif). 컨텍스트가 없거나 빈 문자열이면 오류 없이 0건."""

import os
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from app.db.session import create_session_factory, org_session
from tests.db.conftest import (
    API_DIR,
    DEMO,
    OTHER,
    OWNER,
    _recreate_db,
    _url,
    make_engine,
    set_org,
)

RLS_TABLES_SQL = """
    select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
     where n.nspname = 'public' and c.relkind = 'r' and c.relrowsecurity order by 1
"""
OLD_EXPR_COUNT_SQL = """
    select count(*) from pg_policies
     where (coalesce(qual,'') ~ 'app\\.current_org' and qual !~* 'nullif')
        or (coalesce(with_check,'') ~ 'app\\.current_org' and with_check !~* 'nullif')
"""
NEW_EXPR_COUNT_SQL = "select count(*) from pg_policies where coalesce(qual,'') ~* 'nullif'"


def _rls_tables(conn: Connection) -> list[str]:
    return [r[0] for r in conn.execute(text(RLS_TABLES_SQL))]


def test_all_rls_tables_found(owner: Connection) -> None:
    tables = _rls_tables(owner)
    assert len(tables) >= 15
    for t in ("evidence", "member", "certification_target", "audit_event", "evidence_embedding"):
        assert t in tables


def test_reused_pool_connection_without_context_returns_zero_rows(
    app_engine: Engine, owner: Connection
) -> None:
    tables = _rls_tables(owner)
    factory = create_session_factory(app_engine)
    with org_session(
        DEMO, factory
    ) as s:  # 풀 연결에 SET LOCAL을 한 번 걸었다 풀어 빈 문자열을 남긴다
        s.execute(text("select 1"))
    with factory.begin() as s:
        # 실제로 NULL이 아니라 빈 문자열 경로인지 확인한다
        assert s.scalar(text("select current_setting('app.current_org', true)")) == ""
        for t in tables:
            assert s.scalar(text(f'select count(*) from "{t}"')) == 0, t


def test_empty_string_context_returns_zero_rows(app: Connection, owner: Connection) -> None:
    set_org(app, "")
    for t in _rls_tables(owner):
        assert app.scalar(text(f'select count(*) from "{t}"')) == 0, t


def test_insert_without_context_blocked_by_policy(app: Connection) -> None:
    set_org(app, "")
    with pytest.raises(DBAPIError, match="row-level security"), app.begin_nested():
        app.execute(
            text("insert into supplier (organization_id, name) values (:o, 'x')"), {"o": str(DEMO)}
        )


def test_normal_context_sees_only_own_org(app: Connection) -> None:
    set_org(app, DEMO)
    assert app.scalar(text("select count(*) from evidence")) == 10
    other = {"o": str(DEMO)}
    assert app.scalar(text("select count(*) from evidence where organization_id <> :o"), other) == 0
    assert app.scalar(text("select count(*) from organization")) == 1
    set_org(app, OTHER)
    assert app.scalar(text("select count(*) from evidence where organization_id = :o"), other) == 0


def test_no_policy_keeps_old_unguarded_expression(owner: Connection) -> None:
    total = owner.scalar(text("select count(*) from pg_policies where schemaname = 'public'"))
    assert total == 21
    assert owner.scalar(text(OLD_EXPR_COUNT_SQL)) == 0
    assert owner.scalar(text(NEW_EXPR_COUNT_SQL)) == total
    uncovered = owner.execute(
        text(
            """
            select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
             where n.nspname = 'public' and c.relkind = 'r' and c.relrowsecurity
               and not exists (select 1 from pg_policies p where p.tablename = c.relname)
            """
        )
    ).all()
    assert uncovered == []


SNAPSHOT_SQL = """
    select policyname, tablename, cmd, roles::text, qual, with_check
      from pg_policies where schemaname = 'public' order by tablename, policyname
"""


@contextmanager
def _clone(test_db: str, owner_engine: Engine, app_engine: Engine) -> Iterator[tuple[Config, str]]:
    name = f"{test_db}_r3"
    owner_engine.dispose()
    app_engine.dispose()
    _recreate_db(name, template=test_db)
    try:
        pw = os.environ.get("PGPASSWORD", "migrator-local-only")
        cfg = Config(str(API_DIR / "alembic.ini"))
        cfg.set_main_option("sqlalchemy.url", _url(OWNER, pw, name).render_as_string(False))
        yield cfg, name
    finally:
        admin = make_engine(OWNER, "postgres").execution_options(isolation_level="AUTOCOMMIT")
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def _snapshot(db: str) -> list[tuple]:
    eng = make_engine(OWNER, db)
    with eng.connect() as c:
        rows = [tuple(r) for r in c.execute(text(SNAPSHOT_SQL))]
    eng.dispose()
    return rows


def test_downgrade_upgrade_roundtrip_on_template_clone(
    test_db: str, owner_engine: Engine, app_engine: Engine
) -> None:
    with _clone(test_db, owner_engine, app_engine) as (cfg, name):
        head = _snapshot(name)
        command.downgrade(cfg, "0002")
        old = _snapshot(name)
        eng = make_engine(OWNER, name)
        with eng.connect() as c:
            assert c.scalar(text(OLD_EXPR_COUNT_SQL)) == 21
            assert c.scalar(text(NEW_EXPR_COUNT_SQL)) == 0
        eng.dispose()
        # 0002 상태는 이름·명령·역할이 같고 식만 옛 식이다
        assert [r[:4] for r in old] == [r[:4] for r in head]
        assert all("NULLIF" not in (r[4] or "") + (r[5] or "") for r in old)
        assert all("NULLIF" in (r[4] or "") for r in head)
        command.upgrade(cfg, "head")
        assert _snapshot(name) == head
        command.downgrade(cfg, "0002")
        assert _snapshot(name) == old  # 두 번째 왕복에서도 0002 상태가 같다


def test_upgrade_fails_when_policy_has_unexpected_form(
    test_db: str, owner_engine: Engine, app_engine: Engine
) -> None:
    with _clone(test_db, owner_engine, app_engine) as (cfg, name):
        command.downgrade(cfg, "0002")
        eng = make_engine(OWNER, name)
        with eng.begin() as c:  # 의미는 같지만 deparse 형태가 다른 식
            c.execute(
                text(
                    "alter policy org_isolation on evidence using "
                    "(organization_id::text = current_setting('app.current_org', true))"
                )
            )
        eng.dispose()
        with pytest.raises(Exception, match="not rewritten"):
            command.upgrade(cfg, "head")
        # 실패한 upgrade는 되돌려져 0002 상태 그대로다
        eng = make_engine(OWNER, name)
        with eng.connect() as c:
            assert c.scalar(text("select version_num from alembic_version")) == "0002"
            assert c.scalar(text(NEW_EXPR_COUNT_SQL)) == 0
        eng.dispose()


def test_rewrite_is_idempotent_on_already_migrated_db(owner: Connection) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "rev0003", API_DIR / "migrations" / "versions" / "0003_rls_nullif.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    before = [tuple(r) for r in owner.execute(text(SNAPSHOT_SQL))]
    raw = owner.connection.driver_connection
    raw.execute(mod._rewrite_sql(mod._OLD, mod._NEW, mod._NO_NULLIF))  # 바꿀 것 0개, 남은 것 0개
    assert [tuple(r) for r in owner.execute(text(SNAPSHOT_SQL))] == before
