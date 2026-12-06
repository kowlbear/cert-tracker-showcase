"""다섯 번째 리비전: 인증 목표의 선행 목표 (ADR-016 C10)."""

import os
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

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

COL_SQL = """
    select count(*) from information_schema.columns
     where table_name = 'certification_target' and column_name = 'prerequisite_target_id'
"""
TRG_SQL = "select count(*) from pg_trigger where tgname = 'trg_target_prerequisite_same_org'"


@contextmanager
def _clone(test_db: str, owner_engine: Engine, app_engine: Engine) -> Iterator[tuple[Config, str]]:
    name = f"{test_db}_r5"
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


def test_self_reference_blocked_and_roundtrip(
    test_db: str, owner_engine: Engine, app_engine: Engine
) -> None:
    with _clone(test_db, owner_engine, app_engine) as (cfg, name):
        eng = make_engine(OWNER, name)
        with eng.connect() as c:
            assert c.scalar(text(COL_SQL)) == 1
            assert c.scalar(text(TRG_SQL)) == 1
        with pytest.raises(IntegrityError, match="prerequisite_not_self"):
            with eng.begin() as c:
                c.execute(
                    text(
                        "UPDATE certification_target SET prerequisite_target_id = id"
                        " WHERE code = 'T-SDLA'"
                    )
                )
        eng.dispose()
        command.downgrade(cfg, "0004")
        with eng.connect() as c:
            assert c.scalar(text(COL_SQL)) == 0
            assert c.scalar(text(TRG_SQL)) == 0
        eng.dispose()
        command.upgrade(cfg, "head")
        with eng.connect() as c:
            assert c.scalar(text(COL_SQL)) == 1
        eng.dispose()


_INSERT_TARGET = """
    insert into certification_target
      (organization_id, code, name, profile_id, standard, scheme, target_level, prerequisite_target_id)
    select :org, :code, :code, p.id, 'IEC62443-4-2', 'IECEE_CB', 1, :pre
      from profile p where p.standard = 'IEC62443-4-2'
    returning id
"""


def _target(conn: Connection, org, code: str, pre=None):
    return conn.scalar(text(_INSERT_TARGET), {"org": str(org), "code": code, "pre": pre})


def _id(conn: Connection, code: str):
    return conn.scalar(text("select id from certification_target where code = :c"), {"c": code})


def test_delete_prerequisite_sets_link_null(owner: Connection) -> None:
    """선행 목표가 지워지면 연결만 끊기고 목표 행은 남는다(ON DELETE SET NULL)."""
    pre = _target(owner, DEMO, "R5-PRE")
    child = _target(owner, DEMO, "R5-CHILD", pre)
    assert (
        owner.scalar(
            text("select prerequisite_target_id from certification_target where id = :i"),
            {"i": child},
        )
        == pre
    )
    owner.execute(text("delete from certification_target where id = :i"), {"i": pre})
    row = owner.execute(
        text("select prerequisite_target_id from certification_target where id = :i"), {"i": child}
    ).one()
    assert row.prerequisite_target_id is None


@pytest.mark.ac("AC-NFR-5")
def test_cross_org_prerequisite_blocked_for_app_user(app: Connection, owner: Connection) -> None:
    """FK는 회사를 검사하지 않는다. 다른 회사 목표를 선행으로 잇는 쓰기는 거부돼야 한다."""
    other_id = _id(owner, "T-OTHER")
    set_org(app, DEMO)
    # app_user는 다른 회사 목표를 읽지 못하지만, 알아낸 ID로 연결을 시도할 수는 있다
    assert (
        app.scalar(text("select count(*) from certification_target where id = :i"), {"i": other_id})
        == 0
    )
    with pytest.raises(DBAPIError, match="prerequisite"), app.begin_nested():
        app.execute(
            text(
                "update certification_target set prerequisite_target_id = :i"
                " where code = 'T-IS2000-SL2'"
            ),
            {"i": other_id},
        )
    with pytest.raises(DBAPIError, match="prerequisite"), app.begin_nested():
        _target(app, DEMO, "R5-X", other_id)


@pytest.mark.ac("AC-NFR-5")
def test_cross_org_prerequisite_blocked_for_owner(owner: Connection) -> None:
    """소유자 계정(RLS 우회)도 회사가 다른 선행 목표는 잇지 못한다."""
    with pytest.raises(DBAPIError, match="prerequisite"), owner.begin_nested():
        owner.execute(
            text(
                "update certification_target set prerequisite_target_id = :i"
                " where code = 'T-IS2000-SL2'"
            ),
            {"i": _id(owner, "T-OTHER")},
        )


def test_same_org_prerequisite_allowed_for_app_user(app: Connection) -> None:
    set_org(app, DEMO)
    app.execute(
        text(
            "update certification_target set prerequisite_target_id ="
            " (select id from certification_target where code = 'T-SDLA')"
            " where code = 'T-IS2000-SL2'"
        )
    )
    assert (
        app.scalar(
            text(
                "select p.code from certification_target t"
                " join certification_target p on p.id = t.prerequisite_target_id"
                " where t.code = 'T-IS2000-SL2'"
            )
        )
        == "T-SDLA"
    )


@pytest.mark.ac("AC-NFR-5")
def test_other_org_context_cannot_read_demo_prerequisite(app: Connection) -> None:
    set_org(app, OTHER)
    assert app.scalar(text("select count(*) from certification_target where code = 'T-SDLA'")) == 0
    assert (
        app.scalar(text("select count(*) from certification_target where code = 'T-IS2000-SL2'"))
        == 0
    )
