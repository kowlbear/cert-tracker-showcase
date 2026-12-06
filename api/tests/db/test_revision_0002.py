"""두 번째 리비전(M0 결정): platform_audit_event, resolve_membership, 롤 시간대, 컬럼 보완."""

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from tests.db.conftest import DEMO, OTHER, TEST_DB, make_engine, set_org


def _add_platform_event(conn: Connection, action: str = "role.granted") -> None:
    conn.execute(
        text(
            "insert into platform_audit_event (actor_email, actor_role, action, object_type, object_id, payload) "
            "values ('developer@platform.example', 'developer', :a, 'platform_role', 'x', '{\"k\": 1}')"
        ),
        {"a": action},
    )


@pytest.mark.parametrize(
    "stmt", ["update platform_audit_event set action = 'x'", "delete from platform_audit_event"]
)
def test_platform_audit_event_update_delete_rejected_for_app_user(
    app: Connection, stmt: str
) -> None:
    _add_platform_event(app)
    with pytest.raises(DBAPIError, match="permission denied"), app.begin_nested():
        app.execute(text(stmt))


@pytest.mark.parametrize(
    "stmt", ["update platform_audit_event set action = 'x'", "delete from platform_audit_event"]
)
def test_platform_audit_event_update_delete_rejected_by_trigger_for_owner(
    owner: Connection, stmt: str
) -> None:
    _add_platform_event(owner)
    with pytest.raises(DBAPIError, match="append-only"), owner.begin_nested():
        owner.execute(text(stmt))


def test_platform_audit_hash_chain_and_timezone(app: Connection) -> None:
    app.execute(text("SET LOCAL timezone = 'Asia/Seoul'"))
    for i in range(3):
        _add_platform_event(app, f"a{i}")
    app.execute(text("SELECT set_config('timezone', 'UTC', true)"))
    r = app.execute(
        text(
            """
            WITH RECURSIVE chain AS (
              SELECT p.*, 1 n FROM platform_audit_event p WHERE hash_prev IS NULL
              UNION ALL
              SELECT p.*, c.n + 1 FROM platform_audit_event p JOIN chain c ON p.hash_prev = c.hash)
            SELECT count(*) linked, (SELECT count(*) FROM platform_audit_event) total,
                   count(*) FILTER (WHERE hash <> encode(sha256(convert_to(
                     coalesce(hash_prev,'') || '|' || actor_email || '|' || actor_role || '|' || action || '|' ||
                     object_type || '|' || coalesce(object_id,'') || '|' || payload::text || '|' || at::text,
                     'UTF8')), 'hex')) bad
              FROM chain
            """
        )
    ).one()
    assert (r.linked, r.total, r.bad) == (3, 3, 0)


def test_resolve_membership_returns_only_org_and_role(app_fresh: Connection) -> None:
    # 회사 컨텍스트 없이 호출한다(로그인 경로). 회사 테이블 자체는 RLS로 0건이다.
    assert app_fresh.scalar(text("select count(*) from member")) == 0
    res = app_fresh.execute(text("select * from resolve_membership('Security@Demo.example')"))
    assert list(res.keys()) == ["organization_id", "org_role"]
    rows = res.all()
    assert [(str(r.organization_id), r.org_role) for r in rows] == [(str(DEMO), "admin")]
    other = app_fresh.execute(text("select * from resolve_membership('admin@other.example')")).all()
    assert [(str(r.organization_id), r.org_role) for r in other] == [(str(OTHER), "admin")]
    assert (
        app_fresh.execute(text("select * from resolve_membership('nobody@x.example')")).all() == []
    )


def test_resolve_membership_pending_only_when_requested(owner: Connection) -> None:
    owner.execute(
        text(
            "insert into member (organization_id, email, display_name, org_role) "
            "values (:o, 'invitee@demo.example', '초대', 'viewer')"
        ),
        {"o": str(DEMO)},
    )
    owner.execute(text("SET LOCAL ROLE app_user"))  # 앱 계정 권한으로 호출
    assert (
        owner.execute(text("select * from resolve_membership('invitee@demo.example')")).all() == []
    )
    pend = owner.execute(
        text("select * from resolve_membership('invitee@demo.example', true)")
    ).all()
    assert [r.org_role for r in pend] == ["viewer"]


def test_resolve_membership_is_definer_with_fixed_search_path_and_execute_only(
    owner: Connection,
) -> None:
    r = owner.execute(
        text(
            "select p.prosecdef, r.rolname as owner, p.proconfig, "
            "has_function_privilege('app_user', p.oid, 'EXECUTE') app_exec, "
            "has_function_privilege('public', p.oid, 'EXECUTE') public_exec "
            "from pg_proc p join pg_roles r on r.oid = p.proowner where p.proname = 'resolve_membership'"
        )
    ).one()
    assert r.prosecdef is True
    assert r.owner != "app_user"
    assert any(c.startswith("search_path=") for c in r.proconfig)
    assert r.app_exec is True
    assert r.public_exec is False
    # RLS를 우회하는 함수는 resolve_membership 하나뿐이다
    definers = (
        owner.execute(
            text(
                "select p.proname from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
                "where n.nspname = 'public' and p.prosecdef"
            )
        )
        .scalars()
        .all()
    )
    assert definers == ["resolve_membership"]


def test_role_timezone_is_utc(owner: Connection) -> None:
    settings = owner.execute(
        text(
            "select r.rolname, s.setconfig from pg_db_role_setting s join pg_roles r on r.oid = s.setrole "
            "where r.rolname in ('app_user', 'migrator') and s.setdatabase = 0"
        )
    ).all()
    got = {r.rolname: r.setconfig for r in settings}
    for role in ("app_user", "migrator"):
        assert "timezone=utc" in [c.lower() for c in got[role]]
    eng = make_engine("app_user", TEST_DB)
    try:
        with eng.connect() as c:
            assert c.scalar(text("show timezone")) == "UTC"
    finally:
        eng.dispose()


def test_copilot_columns_added(owner: Connection) -> None:
    def cols(table: str) -> set[str]:
        return set(
            owner.execute(
                text("select column_name from information_schema.columns where table_name = :t"),
                {"t": table},
            ).scalars()
        )

    assert {"request_id", "scenario", "first_token_ms", "citation_count", "revisions"} <= cols(
        "copilot_message"
    )
    assert {"created_at", "expires_at", "message_id"} <= cols("copilot_proposal")


@pytest.mark.ac("AC-EVD-03-1")
def test_app_user_cannot_grant_itself_audit_update(app: Connection) -> None:
    set_org(app, DEMO)
    assert (
        app.scalar(
            text(
                "select has_table_privilege('app_user', 'audit_event', 'UPDATE') or has_table_privilege('app_user', 'audit_event', 'DELETE')"
            )
        )
        is False
    )
