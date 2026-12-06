"""회사 격리(RLS). app_user로 실제 정책을 거친다."""

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from tests.db.conftest import DEMO, OTHER, set_org

TENANT_TABLES = [
    "member", "product", "certification_target", "target_control", "task", "evidence",
    "evidence_version", "evidence_link", "review_step", "audit_event", "copilot_session",
    "copilot_message", "copilot_proposal", "copilot_feedback", "supplier", "external_ref",
    "import_batch", "import_row", "outbox_event", "evidence_embedding",
]  # fmt: skip


@pytest.mark.ac("AC-ACC-01-4")
@pytest.mark.ac("AC-NFR-5")
def test_demo_context_sees_no_other_org_evidence(app: Connection) -> None:
    set_org(app, DEMO)
    assert (
        app.scalar(
            text("select count(*) from evidence where organization_id = :o"), {"o": str(OTHER)}
        )
        == 0
    )
    assert app.scalar(text("select count(*) from evidence where title like '타사%'")) == 0
    assert app.scalar(text("select count(*) from evidence")) == 10


@pytest.mark.ac("AC-ACC-01-4")
@pytest.mark.ac("AC-NFR-5")
def test_no_context_sees_nothing(app_fresh: Connection) -> None:
    for table in ["evidence", "member", "certification_target", "audit_event", "target_control"]:
        assert app_fresh.scalar(text(f"select count(*) from {table}")) == 0, table
    assert app_fresh.scalar(text("select count(*) from organization")) == 0


@pytest.mark.ac("AC-ACC-01-4")
@pytest.mark.ac("AC-NFR-5")
def test_other_org_sees_only_own_evidence(app: Connection) -> None:
    set_org(app, OTHER)
    assert app.scalar(text("select count(*) from evidence")) == 1
    assert app.scalar(text("select count(*) from organization")) == 1


@pytest.mark.ac("AC-ACC-01-4")
@pytest.mark.ac("AC-NFR-5")
def test_cannot_write_into_other_org(app: Connection) -> None:
    set_org(app, DEMO)
    with pytest.raises(DBAPIError, match="row-level security"), app.begin_nested():
        app.execute(
            text("insert into supplier (organization_id, name) values (:o, 'x')"), {"o": str(OTHER)}
        )


@pytest.mark.ac("AC-ACC-01-4")
@pytest.mark.ac("AC-NFR-5")
def test_every_tenant_table_has_rls_and_org_isolation_policy(owner: Connection) -> None:
    rows = owner.execute(
        text(
            "select c.relname, c.relrowsecurity, "
            "exists(select 1 from pg_policies p where p.tablename = c.relname and p.policyname = 'org_isolation') pol "
            "from pg_class c join pg_namespace n on n.oid = c.relnamespace "
            "where n.nspname = 'public' and c.relkind = 'r' and exists "
            "(select 1 from pg_attribute a where a.attrelid = c.oid and a.attname = 'organization_id' and not a.attisdropped) "
            "and c.relname <> 'organization'"
        )
    ).all()
    names = {r.relname for r in rows}
    assert set(TENANT_TABLES) <= names
    assert all(r.relrowsecurity and r.pol for r in rows), [
        r.relname for r in rows if not (r.relrowsecurity and r.pol)
    ]


@pytest.mark.ac("AC-ACC-01-4")
@pytest.mark.ac("AC-NFR-5")
def test_app_user_is_not_owner_nor_bypass(owner: Connection) -> None:
    r = owner.execute(
        text("select rolsuper, rolbypassrls from pg_roles where rolname = 'app_user'")
    ).one()
    assert (r.rolsuper, r.rolbypassrls) == (False, False)
    owners = (
        owner.execute(text("select distinct tableowner from pg_tables where schemaname = 'public'"))
        .scalars()
        .all()
    )
    assert "app_user" not in owners
