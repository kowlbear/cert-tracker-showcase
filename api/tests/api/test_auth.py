"""로그인·토큰·요청 컨텍스트 (AC-ACC-01-1~4, AC-NFR-5, 요청 ID)."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from app.adapters.auth import ISSUER
from tests.api.conftest import dev_adapter
from tests.db.conftest import DEMO, M_ADMIN, OTHER, set_org
from tests.helpers import TEST_SIGNING_KEY

OTHER_MEMBER = "00000000-0000-0000-0000-0000000b0001"
Login = Callable[[str], dict[str, str]]


@pytest.mark.ac("AC-ACC-01-1")
def test_dev_login_then_me(api: TestClient, login: Login) -> None:
    res = api.post("/api/v1/auth/dev-login", json={"email": "security@demo.example"})
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"  # noqa: S105
    assert body["expires_in"] > 0
    assert body["organization_id"] == str(DEMO)
    assert body["org_role"] == "admin"
    me = api.get("/api/v1/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    data = me.json()
    assert data["member_id"] == M_ADMIN
    assert data["org_role"] == "admin"
    assert data["organization"]["id"] == str(DEMO)
    # 토큰의 회사·역할은 resolve_membership 결과다(타사 관리자는 타사)
    other = api.get("/api/v1/me", headers=login("admin@other.example")).json()
    assert other["organization"]["id"] == str(OTHER)


@pytest.mark.ac("AC-ACC-01-1")
def test_dev_login_unknown_and_pending_member_rejected(api: TestClient) -> None:
    assert api.post("/api/v1/auth/dev-login", json={"email": "nobody@x.example"}).status_code == 401
    res = api.post(
        "/api/v1/auth/dev-login",
        json={"email": "viewer@demo.example", "organization_id": str(OTHER)},
    )
    assert res.status_code == 401  # 후보에 없는 회사는 고를 수 없다


@pytest.mark.ac("AC-ACC-01-1")
def test_dev_login_multi_org_requires_selection(api: TestClient, app: Connection) -> None:
    app.execute(text("SELECT set_config('app.current_org', :o, true)"), {"o": str(OTHER)})
    app.execute(
        text(
            "INSERT INTO member (organization_id, email, display_name, org_role, joined_at) "
            "VALUES (:o, 'security@demo.example', 'x', 'viewer', now())"
        ),
        {"o": str(OTHER)},
    )
    res = api.post("/api/v1/auth/dev-login", json={"email": "security@demo.example"})
    assert res.status_code == 409
    assert res.json()["code"] == "organization_selection_required"
    res = api.post(
        "/api/v1/auth/dev-login",
        json={"email": "security@demo.example", "organization_id": str(OTHER)},
    )
    assert res.status_code == 200
    assert res.json()["organization_id"] == str(OTHER) and res.json()["org_role"] == "viewer"


@pytest.mark.ac("AC-ACC-01-1")
def test_unauthorized_variants(api: TestClient) -> None:
    now = datetime.now(UTC)
    good = dev_adapter().issue_member_session(UUID(M_ADMIN), DEMO, "admin")
    expired = jwt.encode(
        {"iss": ISSUER, "use": "session", "kind": "member", "sub": M_ADMIN, "org": str(DEMO),
         "role": "admin", "iat": now - timedelta(hours=2), "exp": now - timedelta(hours=1)},
        TEST_SIGNING_KEY, algorithm="HS256",
    )  # fmt: skip
    forged = jwt.encode(
        {"iss": ISSUER, "use": "session", "kind": "member", "sub": M_ADMIN, "org": str(OTHER),
         "role": "admin", "iat": now, "exp": now + timedelta(hours=1)},
        "another-key-another-key-another-key-0000", algorithm="HS256",
    )  # fmt: skip
    tampered = good[:-4] + ("AAAA" if not good.endswith("AAAA") else "BBBB")
    invite = dev_adapter().sign_invite("a@b.example", DEMO, UUID(M_ADMIN))
    cases = {
        "none": {},
        "garbage": {"Authorization": "Bearer abc"},
        "basic": {"Authorization": "Basic abc"},
        "expired": {"Authorization": f"Bearer {expired}"},
        "forged": {"Authorization": f"Bearer {forged}"},
        "tampered": {"Authorization": f"Bearer {tampered}"},
        "invite-as-session": {"Authorization": f"Bearer {invite}"},
    }
    for name, headers in cases.items():
        res = api.get("/api/v1/me", headers={**headers, "X-Request-Id": f"u-{name}"})
        assert res.status_code == 401, name
        assert res.headers["WWW-Authenticate"].startswith("Bearer"), name
        assert res.json() == {
            "code": "unauthorized",
            "message": res.json()["message"],
            "request_id": f"u-{name}",
        }
    ok = api.get("/api/v1/me", headers={"Authorization": f"Bearer {good}"})
    assert ok.status_code == 200


@pytest.mark.ac("AC-ACC-01-2")
@pytest.mark.ac("AC-NFR-5")
def test_company_comes_from_token_rls_applied(api: TestClient, login: Login) -> None:
    demo = api.get("/api/v1/members", headers=login("security@demo.example")).json()["items"]
    other = api.get("/api/v1/members", headers=login("admin@other.example")).json()["items"]
    assert len(demo) == 5 and len(other) == 1
    assert not {m["member_id"] for m in demo} & {m["member_id"] for m in other}


@pytest.mark.ac("AC-ACC-01-3")
@pytest.mark.ac("AC-NFR-5")
def test_organization_in_query_or_body_or_header_is_ignored(
    api: TestClient, login: Login, app: Connection
) -> None:
    h = login("security@demo.example")
    res = api.get(
        f"/api/v1/members?organization_id={OTHER}",
        headers={**h, "X-Organization-Id": str(OTHER)},
    )
    assert {m["member_id"] for m in res.json()["items"]}.isdisjoint({OTHER_MEMBER})
    assert len(res.json()["items"]) == 5
    res = api.post(
        "/api/v1/members/invite",
        headers=h,
        json={"email": "new1@demo.example", "org_role": "viewer", "organization_id": str(OTHER)},
    )
    assert res.status_code == 201
    set_org(app, DEMO)
    row = app.execute(
        text("SELECT organization_id FROM member WHERE email='new1@demo.example'")
    ).one()
    assert row.organization_id == DEMO
    set_org(app, OTHER)
    assert (
        app.execute(text("SELECT count(*) FROM member WHERE email='new1@demo.example'")).scalar()
        == 0
    )


@pytest.mark.ac("AC-ACC-01-4")
@pytest.mark.ac("AC-NFR-5")
def test_other_company_member_is_404(api: TestClient, login: Login) -> None:
    h = login("security@demo.example")
    res = api.get(f"/api/v1/members/{OTHER_MEMBER}", headers={**h, "X-Request-Id": "nf-1"})
    assert res.status_code == 404
    assert res.json() == {
        "code": "not_found",
        "message": res.json()["message"],
        "request_id": "nf-1",
    }
    assert api.get(f"/api/v1/members/{M_ADMIN}", headers=h).status_code == 200
    assert (
        api.get(f"/api/v1/members/{M_ADMIN}", headers=login("admin@other.example")).status_code
        == 404
    )


def test_request_id_round_trip_on_success_and_errors(api: TestClient, login: Login) -> None:
    h = login("viewer@demo.example")
    for path, status in [("/api/v1/me", 200), ("/api/v1/members/" + OTHER_MEMBER, 404)]:
        res = api.get(path, headers={**h, "X-Request-Id": "rt-1"})
        assert res.status_code == status and res.headers["X-Request-Id"] == "rt-1"
    res = api.post(
        "/api/v1/members/invite",
        headers={**h, "X-Request-Id": "rt-2"},
        json={"email": "a@b.example", "org_role": "viewer"},
    )
    assert res.status_code == 403 and res.json()["request_id"] == "rt-2"
    assert res.headers["X-Request-Id"] == "rt-2"
    assert api.get("/api/v1/me").headers["X-Request-Id"]  # 없으면 발급


def test_access_log_has_request_id_and_member_id_without_pii(
    api: TestClient, login: Login, caplog: pytest.LogCaptureFixture
) -> None:
    h = login("security@demo.example")
    with caplog.at_level(logging.INFO, logger="app"):
        api.get("/api/v1/me", headers={**h, "X-Request-Id": "log-1"})
    recs = [r for r in caplog.records if r.name == "app.access" and r.request_id == "log-1"]
    assert recs and recs[0].member_id == M_ADMIN and recs[0].status == 200
    text_all = " ".join(r.getMessage() + str(r.__dict__) for r in caplog.records)
    assert "security@demo.example" not in text_all and "김보안" not in text_all


def test_entra_mode_has_no_dev_login_and_rejects_unknown_tokens(
    make_client: Callable[..., TestClient],
) -> None:
    """entra 모드: 개발용 로그인 경로는 404, 모르는 Bearer 토큰은 401(자세한 검증은 test_entra_auth)."""
    from tests.api.test_entra_auth import entra_settings

    c = make_client(entra_settings())
    assert c.post("/api/v1/auth/dev-login", json={"email": "a@b.example"}).status_code == 404
    res = c.get("/api/v1/me", headers={"Authorization": "Bearer x"})
    assert res.status_code == 401 and res.json()["code"] == "unauthorized"
