"""보안 경로 회귀: 토큰 변형, 초대 토큰, 현재 역할 재확인, 컨텍스트 없는 연결 (AC-ACC-01-1·2·5·6)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from app.adapters.auth import ISSUER
from app.db.session import create_session_factory, get_session_factory, login_session
from app.main import create_app
from tests.api.conftest import FakeMailer, dev_adapter
from tests.db.conftest import DEMO, M_ADMIN, OTHER, make_engine, set_org
from tests.helpers import TEST_SIGNING_KEY, make_settings

Login = Callable[[str], dict[str, str]]
M_DEV = "00000000-0000-0000-0000-0000000a0002"


def _claims(**over: object) -> dict[str, object]:
    now = datetime.now(UTC)
    base: dict[str, object] = {
        "iss": ISSUER, "use": "session", "kind": "member", "sub": M_ADMIN, "org": str(DEMO),
        "role": "admin", "iat": now, "exp": now + timedelta(hours=1),
    }  # fmt: skip
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


@pytest.mark.ac("AC-ACC-01-1")
def test_alg_none_other_alg_and_missing_exp_are_401(api: TestClient) -> None:
    tokens = {
        "alg-none": jwt.encode(_claims(), None, algorithm="none"),
        "hs512": jwt.encode(_claims(), TEST_SIGNING_KEY, algorithm="HS512"),
        "no-exp": jwt.encode(_claims(exp=None), TEST_SIGNING_KEY, algorithm="HS256"),
    }
    for name, token in tokens.items():
        res = api.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 401, name
        assert res.headers["WWW-Authenticate"].startswith("Bearer"), name
    ok = jwt.encode(_claims(), TEST_SIGNING_KEY, algorithm="HS256")
    assert api.get("/api/v1/me", headers={"Authorization": f"Bearer {ok}"}).status_code == 200


@pytest.mark.ac("AC-ACC-01-6")
def test_invite_token_misuse(api: TestClient, login: Login, mailer: FakeMailer) -> None:
    res = api.post(
        "/api/v1/members/invite",
        headers=login("security@demo.example"),
        json={"email": "pend@demo.example", "org_role": "viewer"},
    )
    member_id = UUID(res.json()["member_id"])
    adapter = dev_adapter()
    accept = lambda tok: api.post("/api/v1/invitations/accept", json={"token": tok})  # noqa: E731
    # 타사 회사가 든 초대 토큰
    assert accept(adapter.sign_invite("pend@demo.example", OTHER, member_id)).status_code == 401
    # 만료된 초대 토큰
    expired = dev_adapter(invite_hours=-1).sign_invite("pend@demo.example", DEMO, member_id)
    assert accept(expired).status_code == 401
    # 이미 가입한 구성원의 초대 토큰
    joined = adapter.sign_invite("dev@demo.example", DEMO, UUID(M_DEV))
    assert accept(joined).status_code == 409
    # 정상 토큰은 아직 유효(위 시도가 행을 바꾸지 않았다)
    assert accept(adapter.sign_invite("pend@demo.example", DEMO, member_id)).status_code == 200


@pytest.mark.ac("AC-ACC-01-6")
def test_pending_display_name_is_neutral_and_accept_can_set_name(
    api: TestClient, login: Login, mailer: FakeMailer
) -> None:
    admin = login("security@demo.example")
    api.post(
        "/api/v1/members/invite",
        headers=admin,
        json={"email": "p1@demo.example", "org_role": "viewer"},
    )
    api.post(
        "/api/v1/members/invite",
        headers=admin,
        json={"email": "p2@demo.example", "org_role": "viewer"},
    )
    items = api.get("/api/v1/members", headers=login("viewer@demo.example")).json()["items"]
    pending = [m for m in items if m["status"] == "pending"]
    assert [m["display_name"] for m in pending] == ["초대 대기", "초대 대기"]
    assert "email" not in pending[0]  # viewer에게 이메일 비노출
    t1, t2 = (m[2].split("token=")[1].split()[0] for m in mailer.sent[:2])
    named = api.post("/api/v1/invitations/accept", json={"token": t1, "display_name": " 홍길동 "})
    assert named.status_code == 200
    unnamed = api.post("/api/v1/invitations/accept", json={"token": t2})
    assert unnamed.status_code == 200
    names = {
        m["display_name"]
        for m in api.get("/api/v1/members", headers=admin).json()["items"]
        if m["member_id"] in (named.json()["member_id"], unnamed.json()["member_id"])
    }
    assert names == {"홍길동", "초대 대기"}


@pytest.mark.ac("AC-ACC-01-5")
def test_demoted_role_is_enforced_from_db_not_token(
    api: TestClient, login: Login, app: Connection
) -> None:
    admin = login("security@demo.example")  # 토큰에는 admin
    set_org(app, DEMO)
    app.execute(text("UPDATE member SET org_role='viewer' WHERE id=:i"), {"i": M_ADMIN})
    res = api.post(
        "/api/v1/members/invite",
        headers=admin,
        json={"email": "late@demo.example", "org_role": "viewer"},
    )
    assert res.status_code == 403
    me = api.get("/api/v1/me", headers=admin).json()
    assert me["org_role"] == "viewer"  # /me와 권한 검사가 같은 값
    assert api.get("/api/v1/members", headers=admin).status_code == 200


@pytest.mark.ac("AC-ACC-01-1")
def test_unjoined_or_deleted_member_token_is_401(
    api: TestClient, login: Login, app: Connection
) -> None:
    h = login("dev@demo.example")
    set_org(app, DEMO)
    app.execute(text("UPDATE member SET joined_at=NULL WHERE id=:i"), {"i": M_DEV})
    for path in ("/api/v1/me", "/api/v1/members"):
        res = api.get(path, headers=h)
        assert res.status_code == 401, path
        assert res.headers["WWW-Authenticate"].startswith("Bearer")


@pytest.mark.ac("AC-ACC-01-2")
@pytest.mark.ac("AC-NFR-5")
def test_no_company_rows_without_context_on_fresh_connection(test_db: str) -> None:
    """세이브포인트 격리 없이 실제 커밋 경로(읽기 전용 호출만)로 확인한다."""
    engine = make_engine("app_user", test_db)
    try:
        with engine.connect() as conn:  # app.current_org가 한 번도 설정되지 않은 새 연결
            assert conn.execute(text("SELECT count(*) FROM member")).scalar() == 0
        factory = create_session_factory(engine)
        application = create_app(make_settings())
        application.dependency_overrides[get_session_factory] = lambda: factory
        client = TestClient(application, raise_server_exceptions=False)
        token = client.post("/api/v1/auth/dev-login", json={"email": "security@demo.example"})
        h = {"Authorization": f"Bearer {token.json()['access_token']}"}
        assert len(client.get("/api/v1/members", headers=h).json()["items"]) == 5
        with login_session(
            factory
        ) as session:  # 풀에서 재사용된 연결에도 회사 컨텍스트가 새지 않는다
            assert session.execute(text("SELECT count(*) FROM member")).scalar() == 0
        assert client.get("/api/v1/members").status_code == 401
    finally:
        engine.dispose()
