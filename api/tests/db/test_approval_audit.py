"""자기 승인 방지, 감사 로그 추가 전용·해시 체인, 승인된 증적 버전 불변."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from tests.db.conftest import DEMO, M_ADMIN, M_DEV, set_org

# audit_event_chain과 같은 입력 순서. at::text는 UTC에서 계산한다(검증은 시간대 독립).
CHAIN_VERIFY_SQL = """
WITH RECURSIVE chain AS (
    SELECT a.*, 1 AS n FROM audit_event a WHERE a.organization_id = :org AND a.hash_prev IS NULL
    UNION ALL
    SELECT b.*, c.n + 1 FROM audit_event b JOIN chain c
      ON b.hash_prev = c.hash AND b.organization_id = :org
), recomputed AS (
    SELECT n, hash, hash_prev,
           encode(sha256(convert_to(
             coalesce(hash_prev,'') || '|' || organization_id::text || '|' || actor_kind || '|' ||
             coalesce(actor_member_id::text,'') || '|' || action || '|' || object_type || '|' ||
             coalesce(object_id::text,'') || '|' || coalesce(object_version::text,'') || '|' ||
             payload::text || '|' || at::text, 'UTF8')), 'hex') AS expect
      FROM chain
)
SELECT (SELECT count(*) FROM audit_event WHERE organization_id = :org) AS total,
       count(*) AS linked,
       count(*) FILTER (WHERE hash <> expect) AS bad
  FROM recomputed
"""


def _verify_chain(conn: Connection, org: UUID) -> tuple[int, int, int]:
    conn.execute(text("SELECT set_config('timezone', 'UTC', true)"))
    r = conn.execute(text(CHAIN_VERIFY_SQL), {"org": str(org)}).one()
    return r.total, r.linked, r.bad


def _uploader_version(conn: Connection) -> tuple[str, str]:
    """EV-0004(pending, 업로더 = 박품질)이 아니라 승인된 EV-0001 버전으로 시험한다."""
    r = conn.execute(
        text(
            "select ev.id, ev.uploaded_by from evidence_version ev join evidence e on e.id = ev.evidence_id "
            "where e.code = 'EV-0001' and e.organization_id = :o"
        ),
        {"o": str(DEMO)},
    ).one()
    return str(r.id), str(r.uploaded_by)


@pytest.mark.ac("AC-EVD-02-1")
def test_uploader_cannot_approve_own_evidence(app: Connection) -> None:
    set_org(app, DEMO)
    version_id, uploader = _uploader_version(app)
    with pytest.raises(DBAPIError, match="self approval is not allowed"), app.begin_nested():
        app.execute(
            text(
                "insert into review_step (organization_id, evidence_version_id, stage, actor_member_id, decision) "
                "values (:o, :v, 'approve', :a, 'approved')"
            ),
            {"o": str(DEMO), "v": version_id, "a": uploader},
        )


@pytest.mark.ac("AC-EVD-02-1")
def test_other_member_can_approve(app: Connection) -> None:
    set_org(app, DEMO)
    version_id, uploader = _uploader_version(app)
    approver = M_ADMIN if uploader != M_ADMIN else M_DEV
    app.execute(
        text(
            "insert into review_step (organization_id, evidence_version_id, stage, actor_member_id, decision) "
            "values (:o, :v, 'approve', :a, 'approved')"
        ),
        {"o": str(DEMO), "v": version_id, "a": approver},
    )


@pytest.mark.ac("AC-EVD-03-1")
@pytest.mark.parametrize("stmt", ["update audit_event set action = 'x'", "delete from audit_event"])
def test_audit_event_update_delete_rejected_for_app_user(app: Connection, stmt: str) -> None:
    set_org(app, DEMO)
    with pytest.raises(DBAPIError, match="permission denied"), app.begin_nested():
        app.execute(text(stmt))


@pytest.mark.ac("AC-EVD-03-1")
@pytest.mark.parametrize("stmt", ["update audit_event set action = 'x'", "delete from audit_event"])
def test_audit_event_update_delete_rejected_by_trigger_for_owner(
    owner: Connection, stmt: str
) -> None:
    """권한이 있는 소유자도 트리거가 막는다."""
    with pytest.raises(DBAPIError, match="append-only"), owner.begin_nested():
        owner.execute(text(stmt))


@pytest.mark.ac("AC-EVD-03-2")
def test_audit_hash_chain_verifies(owner: Connection) -> None:
    total, linked, bad = _verify_chain(owner, DEMO)
    assert total == 17
    assert linked == total
    assert bad == 0


@pytest.mark.ac("AC-EVD-03-2")
def test_audit_chain_verifies_after_session_timezone_change(app: Connection) -> None:
    """세션 시간대를 바꾼 채 새 이벤트를 기록해도 체인 검증이 통과한다(C4·C5)."""
    set_org(app, DEMO)
    app.execute(text("SET LOCAL timezone = 'Asia/Seoul'"))
    app.execute(
        text(
            "insert into audit_event (organization_id, actor_kind, action, object_type, at) "
            "values (:o, 'system', 'test.event', 'test', :at)"
        ),
        {"o": str(DEMO), "at": datetime(2026, 12, 10, 3, 4, 5, 123000, tzinfo=UTC)},
    )
    total, linked, bad = _verify_chain(app, DEMO)
    assert (total, linked, bad) == (18, 18, 0)


@pytest.mark.ac("AC-EVD-02-3")
@pytest.mark.parametrize("assign", ["blob_path = 'demo/changed.pdf'", "sha256 = repeat('a', 64)"])
def test_approved_evidence_version_file_cannot_change(owner: Connection, assign: str) -> None:
    with pytest.raises(DBAPIError, match="immutable"), owner.begin_nested():
        owner.execute(
            text(f"update evidence_version set {assign} where approval_status = 'approved'")
        )


@pytest.mark.ac("AC-EVD-02-3")
def test_non_approved_version_file_can_change_and_new_version_allowed(owner: Connection) -> None:
    n = owner.execute(
        text(
            "update evidence_version set blob_path = blob_path || '.x' "
            "where approval_status = 'draft'"
        )
    ).rowcount
    assert n >= 1
    owner.execute(
        text(
            "insert into evidence_version (organization_id, evidence_id, version, blob_path, sha256, uploaded_by) "
            "select organization_id, evidence_id, 2, 'demo/v2.pdf', repeat('b', 64), uploaded_by "
            "from evidence_version where approval_status = 'approved' limit 1"
        )
    )
