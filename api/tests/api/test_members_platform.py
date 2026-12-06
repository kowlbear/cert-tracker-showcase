"""초대·권한·플랫폼 역할 (AC-ACC-01-5·6, AC-ACC-02-1·2)."""

import os
import time
from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from app.adapters.mail import SmtpMailer
from tests.api.conftest import FakeMailer
from tests.db.conftest import DEMO, set_org
from tests.helpers import make_settings

Login = Callable[[str], dict[str, str]]


def _token_from_mail(body: str) -> str:
    return body.split("token=")[1].split()[0]


@pytest.mark.ac("AC-ACC-01-5")
def test_viewer_and_editor_cannot_invite(
    api: TestClient, login: Login, app: Connection, mailer: FakeMailer
) -> None:
    for email in ("viewer@demo.example", "dev@demo.example"):
        res = api.post(
            "/api/v1/members/invite",
            headers=login(email),
            json={"email": "blocked@demo.example", "org_role": "viewer"},
        )
        assert res.status_code == 403 and res.json()["code"] == "forbidden"
    set_org(app, DEMO)
    assert (
        app.execute(text("SELECT count(*) FROM member WHERE email='blocked@demo.example'")).scalar()
        == 0
    )
    assert mailer.sent == []
    # 읽기는 허용
    assert api.get("/api/v1/members", headers=login("viewer@demo.example")).status_code == 200


@pytest.mark.ac("AC-ACC-01-6")
def test_invite_creates_pending_and_join_only_by_accept(
    api: TestClient, login: Login, app: Connection, mailer: FakeMailer
) -> None:
    admin = login("security@demo.example")
    res = api.post(
        "/api/v1/members/invite",
        headers=admin,
        json={"email": "Newbie@Demo.example", "org_role": "editor"},
    )
    assert res.status_code == 201 and res.json()["status"] == "pending"
    set_org(app, DEMO)
    row = app.execute(
        text("SELECT org_role, joined_at FROM member WHERE email='newbie@demo.example'")
    ).one()
    assert row.org_role == "editor" and row.joined_at is None
    assert [m[0] for m in mailer.sent] == ["newbie@demo.example"]
    # 수락 전에는 로그인할 수 없다
    assert (
        api.post("/api/v1/auth/dev-login", json={"email": "newbie@demo.example"}).status_code == 401
    )
    token = _token_from_mail(mailer.sent[0][2])
    # 변조된 초대 토큰은 거부
    bad = api.post("/api/v1/invitations/accept", json={"token": token[:-3] + "xyz"})
    assert bad.status_code == 401
    ok = api.post("/api/v1/invitations/accept", json={"token": token})
    assert ok.status_code == 200 and ok.json()["org_role"] == "editor"
    assert ok.json()["organization_id"] == str(DEMO)
    me = api.get("/api/v1/me", headers={"Authorization": f"Bearer {ok.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["org_role"] == "editor"
    assert api.post("/api/v1/invitations/accept", json={"token": token}).status_code == 409
    assert (
        api.post("/api/v1/auth/dev-login", json={"email": "newbie@demo.example"}).status_code == 200
    )


@pytest.mark.ac("AC-ACC-01-6")
def test_invite_validation_and_duplicates(api: TestClient, login: Login) -> None:
    admin = login("security@demo.example")
    bad_role = api.post(
        "/api/v1/members/invite",
        headers=admin,
        json={"email": "x@demo.example", "org_role": "owner"},
    )
    assert bad_role.status_code == 422
    dup = api.post(
        "/api/v1/members/invite",
        headers=admin,
        json={"email": "dev@demo.example", "org_role": "viewer"},
    )
    assert dup.status_code == 409


@pytest.mark.ac("AC-ACC-01-6")
def test_accept_requires_invite_token_not_session_token(api: TestClient, login: Login) -> None:
    session_token = login("security@demo.example")["Authorization"].split()[1]
    assert api.post("/api/v1/invitations/accept", json={"token": session_token}).status_code == 401


@pytest.mark.ac("AC-ACC-02-1")
def test_non_developer_cannot_grant_operator(
    api: TestClient, login: Login, login_platform: Login, app: Connection
) -> None:
    body = {"email": "someone@platform.example", "role": "operator"}
    assert (
        api.post(
            "/api/v1/platform/roles", json=body, headers=login("security@demo.example")
        ).status_code
        == 403
    )
    res = api.post(
        "/api/v1/platform/roles", json=body, headers=login_platform("operator@platform.example")
    )
    assert res.status_code == 403 and res.json()["code"] == "forbidden"
    assert api.post("/api/v1/platform/roles", json=body).status_code == 401
    assert (
        api.delete(
            "/api/v1/platform/roles?email=operator@platform.example",
            headers=login_platform("operator@platform.example"),
        ).status_code
        == 403
    )
    assert app.execute(text("SELECT count(*) FROM platform_audit_event")).scalar() == 0


@pytest.mark.ac("AC-ACC-02-2")
def test_developer_grant_and_revoke_operator_writes_audit(
    api: TestClient, login_platform: Login, app: Connection
) -> None:
    dev = login_platform("developer@platform.example")
    res = api.post("/api/v1/platform/roles", json={"email": "New.Op@platform.example"}, headers=dev)
    assert res.status_code == 201
    assert (
        api.post(
            "/api/v1/platform/roles", json={"email": "new.op@platform.example"}, headers=dev
        ).status_code
        == 409
    )
    op = login_platform("new.op@platform.example")
    me = api.get("/api/v1/me", headers=op).json()
    assert me == {
        "kind": "platform",
        "email": "new.op@platform.example",
        "platform_roles": ["operator"],
    }

    res = api.delete("/api/v1/platform/roles?email=new.op@platform.example", headers=dev)
    assert res.status_code == 200
    # 회수 즉시 반영: 기존 토큰의 유효 역할도 비어 있고 새 로그인은 거부
    assert api.get("/api/v1/me", headers=op).json()["platform_roles"] == []
    assert (
        api.post(
            "/api/v1/auth/dev-login/platform", json={"email": "new.op@platform.example"}
        ).status_code
        == 401
    )
    assert (
        api.delete("/api/v1/platform/roles?email=new.op@platform.example", headers=dev).status_code
        == 404
    )

    rows = app.execute(
        text(
            "SELECT actor_email, actor_role, action, payload FROM platform_audit_event ORDER BY id"
        )
    ).all()
    assert [r.action for r in rows] == ["platform_role.grant", "platform_role.revoke"]
    assert all(
        r.actor_email == "developer@platform.example" and r.actor_role == "developer" for r in rows
    )
    assert rows[0].payload == {"email": "new.op@platform.example", "role": "operator"}


def test_member_token_has_no_platform_login_and_platform_has_no_company_data(
    api: TestClient, login_platform: Login
) -> None:
    assert (
        api.post(
            "/api/v1/auth/dev-login/platform", json={"email": "security@demo.example"}
        ).status_code
        == 401
    )
    assert (
        api.get("/api/v1/members", headers=login_platform("developer@platform.example")).status_code
        == 403
    )


def test_smtp_mailer_failure_is_502_without_pii_in_logs(
    make_client: Callable[..., TestClient], app: Connection, caplog: pytest.LogCaptureFixture
) -> None:
    c = make_client(make_settings())
    c.app.dependency_overrides.pop(__import__("app.deps", fromlist=["get_mailer"]).get_mailer)
    c.app.state.mailer = SmtpMailer("127.0.0.1", 1, "a@b.example")  # 닫힌 포트
    token = c.post("/api/v1/auth/dev-login", json={"email": "security@demo.example"}).json()[
        "access_token"
    ]
    res = c.post(
        "/api/v1/members/invite",
        headers={"Authorization": f"Bearer {token}"},
        json={"email": "z@demo.example", "org_role": "viewer"},
    )
    assert res.status_code == 502
    assert res.json()["code"] == "mail_send_failed"
    assert "다시 요청하면 메일을 재발송" in res.json()["message"]
    logs = " ".join(r.getMessage() + str(r.__dict__) + (r.exc_text or "") for r in caplog.records)
    assert "z@demo.example" not in logs and "z@demo" not in logs
    assert any(r.getMessage() == "invitation mail failed" for r in caplog.records)
    # 운영에서는 초대 행이 별도 연결로 이미 커밋된다. 세이브포인트 하네스는 바깥(require_role)
    # 세이브포인트가 오류로 롤백되며 같이 되돌리므로 행 존재 단언은 하지 않는다.


@pytest.mark.ac("AC-ACC-01-6")
@pytest.mark.skipif(
    not os.environ.get("MAILPIT_INTEGRATION"),
    reason="MAILPIT_INTEGRATION=1 일 때만(로컬 Mailpit 필요)",
)
def test_invite_mail_reaches_mailpit(make_client: Callable[..., TestClient]) -> None:
    host = os.environ.get("MAILPIT_SMTP_HOST", "localhost")
    api_url = os.environ.get("MAILPIT_URL", "http://localhost:8025")
    c = make_client(make_settings(mail_mode="smtp", smtp_host=host, smtp_port=1025))
    from app.deps import get_mailer

    c.app.dependency_overrides.pop(get_mailer)  # 실제 SmtpMailer 사용
    token = c.post("/api/v1/auth/dev-login", json={"email": "security@demo.example"}).json()[
        "access_token"
    ]
    to = f"mailpit-{int(time.time() * 1000)}@demo.example"
    res = c.post(
        "/api/v1/members/invite",
        headers={"Authorization": f"Bearer {token}"},
        json={"email": to, "org_role": "viewer"},
    )
    assert res.status_code == 201, res.text
    found = None
    for _ in range(20):
        msgs = httpx.get(f"{api_url}/api/v1/messages", timeout=5).json()["messages"]
        found = next((m for m in msgs if any(t["Address"] == to for t in m["To"])), None)
        if found:
            break
        time.sleep(0.25)
    assert found is not None, "Mailpit에 초대 메일이 없다"
    detail = httpx.get(f"{api_url}/api/v1/message/{found['ID']}", timeout=5).json()
    assert "token=" in detail["Text"]
    httpx.request("DELETE", f"{api_url}/api/v1/messages", json={"IDs": [found["ID"]]}, timeout=5)
