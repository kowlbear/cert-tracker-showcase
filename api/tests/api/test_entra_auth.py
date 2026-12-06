"""AUTH_MODE=entra 계약 테스트(B3). 실제 Entra 없이: 테스트 RSA 키로 서명한 토큰 + 주입한 키 조회.

실제 PostgreSQL(RLS 적용)을 쓴다. 회사·역할은 resolve_membership 결과로만 정해지는지,
토큰의 임의 클레임이 회사를 정하지 못하는지, 초대받지 않은 이메일이 거부되는지를 본다.
검증하지 못하는 것(실제 CIAM 발급자·JWKS 주소·클레임 모양)은 보고서의 미검증 목록에 있다.
"""

import re
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from app.adapters.auth import EntraAuthAdapter, EntraTokenVerifier
from app.config import Settings, entra_issuer
from app.db.session import SessionFactory, get_session_factory
from app.deps import get_mailer
from app.errors import ApiError
from app.main import create_app
from tests.api.conftest import FakeMailer
from tests.db.conftest import DEMO, M_ADMIN, OTHER, set_org
from tests.helpers import TEST_SIGNING_KEY, make_settings

TENANT = "11111111-2222-3333-4444-555555555555"
CLIENT = "api-client-id"
KID = "kid-1"
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def entra_settings(**kw: object) -> Settings:
    return make_settings(
        auth_mode="entra",
        entra_tenant_id=TENANT,
        entra_tenant_subdomain="contoso",
        entra_client_id=CLIENT,
        **kw,
    )


def make_token(
    email: str | None = "security@demo.example",
    *,
    key: Any = _KEY,
    alg: str = "RS256",
    drop: tuple[str, ...] = (),
    **overrides: Any,
) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": entra_issuer(entra_settings()),
        "aud": CLIENT,
        "sub": "subject-1",
        "oid": "oid-1",
        "tid": TENANT,
        "iat": now,
        "exp": now + 600,
        "email": email,
    }
    claims.update(overrides)
    for name in drop:
        claims.pop(name, None)
    if email is None:
        claims.pop("email")
    return jwt.encode(claims, key, algorithm=alg, headers={"kid": KID})


def build_verifier() -> EntraTokenVerifier:
    return EntraTokenVerifier(
        issuer=entra_issuer(entra_settings()),
        audiences=[CLIENT],
        key_resolver=lambda token: _KEY.public_key(),
        tenant_id=TENANT,
    )


@pytest.fixture
def entra(factory: SessionFactory, mailer: FakeMailer) -> TestClient:
    settings = entra_settings()
    application = create_app(settings)
    application.state.auth = EntraAuthAdapter(
        TEST_SIGNING_KEY, timedelta(minutes=60), timedelta(hours=24), build_verifier()
    )
    application.dependency_overrides[get_session_factory] = lambda: factory
    application.dependency_overrides[get_mailer] = lambda: mailer
    return TestClient(application, raise_server_exceptions=False)


def login(c: TestClient, token: str, **extra: Any) -> Any:
    return c.post("/api/v1/auth/entra/login", json={"id_token": token, **extra})


def bearer(res: Any) -> dict[str, str]:
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.ac("AC-ACC-01-1")
def test_entra_login_then_me(entra: TestClient) -> None:
    res = login(entra, make_token("Security@Demo.example"))  # 대소문자는 무시
    body = res.json()
    assert res.status_code == 200 and body["organization_id"] == str(DEMO)
    assert body["org_role"] == "admin" and body["member_id"] == M_ADMIN
    me = entra.get("/api/v1/me", headers=bearer(res)).json()
    assert me["member_id"] == M_ADMIN and me["organization"]["id"] == str(DEMO)


def test_uninvited_and_pending_emails_rejected_same_way(
    entra: TestClient, mailer: FakeMailer
) -> None:
    """공개 가입 없음: 모르는 이메일·수락 전 초대는 같은 401(존재 여부를 드러내지 않는다)."""
    admin = bearer(login(entra, make_token()))
    entra.post(
        "/api/v1/members/invite",
        headers=admin,
        json={"email": "pending@demo.example", "org_role": "viewer"},
    )
    unknown = login(entra, make_token("nobody@nowhere.example"))
    pending = login(entra, make_token("pending@demo.example"))
    assert unknown.status_code == pending.status_code == 401
    assert unknown.json()["code"] == pending.json()["code"] == "unauthorized"
    assert unknown.json()["message"] == pending.json()["message"]
    assert unknown.json()["request_id"]


def _bad_tokens() -> dict[str, str]:
    now = int(time.time())
    public_pem_forged = jwt.encode(  # 공개 키를 HS256 비밀로 쓰는 알고리즘 혼동 공격
        {"iss": entra_issuer(entra_settings()), "aud": CLIENT, "sub": "s", "iat": now,
         "exp": now + 600, "email": "security@demo.example"},
        "public-key-as-secret-0123456789-abcdef",
        algorithm="HS256",
    )  # fmt: skip
    return {
        "bad_signature": make_token(key=_OTHER_KEY),
        "wrong_issuer": make_token(iss="https://evil.example/v2.0"),
        "wrong_audience": make_token(aud="someone-else"),
        "expired": make_token(exp=now - 3600),
        "missing_exp": make_token(drop=("exp",)),
        "missing_aud": make_token(drop=("aud",)),
        "missing_email": make_token(None),
        "wrong_tenant": make_token(tid="99999999-2222-3333-4444-555555555555"),
        "missing_tid": make_token(drop=("tid",)),
        "non_ascii_email": make_token("security@demo.example".replace("s", "017f", 1)),
        "kelvin_sign_email": make_token("212a@demo.example"),
        "hs256_forged": public_pem_forged,
        "alg_none": jwt.encode(
            {"iss": entra_issuer(entra_settings()), "aud": CLIENT, "sub": "s",
             "exp": now + 600, "iat": now, "email": "security@demo.example"},
            None,
            algorithm="none",
        ),
        "garbage": "not-a-jwt",
    }  # fmt: skip


@pytest.mark.parametrize("name", sorted(_bad_tokens()))
def test_invalid_tokens_rejected(entra: TestClient, name: str) -> None:
    res = login(entra, _bad_tokens()[name])
    assert res.status_code == 401, (name, res.text)
    assert res.json()["code"] == "unauthorized" and res.json()["request_id"]
    assert res.headers["WWW-Authenticate"].startswith("Bearer")


def test_expired_token_message(entra: TestClient) -> None:
    res = login(entra, make_token(exp=int(time.time()) - 3600))
    assert "만료" in res.json()["message"]


def test_token_claims_never_choose_company_or_role(entra: TestClient, app: Connection) -> None:
    """토큰에 다른 회사·역할 클레임을 실어도 무시된다: 회사·역할은 resolve_membership 결과."""
    token = make_token(
        org=str(OTHER),
        organization_id=str(OTHER),
        tid_org=str(OTHER),
        extension_OrganizationId=str(OTHER),
        roles=["admin", "developer"],
        groups=[str(OTHER)],
        org_role="admin",
        kind="platform",
    )
    res = login(entra, make_token("dev@demo.example", org=str(OTHER), roles=["admin"]))
    assert res.status_code == 200
    assert res.json()["organization_id"] == str(DEMO) and res.json()["org_role"] == "editor"
    res = login(entra, token, organization_id=str(OTHER))  # 요청 본문의 회사도 후보에 없으면 거부
    assert res.status_code == 401
    # 토큰으로 플랫폼 권한을 주장해도 platform_role 표에 없으면 거부
    assert (
        entra.post("/api/v1/auth/entra/login/platform", json={"id_token": token}).status_code == 401
    )


def test_multi_company_requires_selection_without_listing_candidates(
    entra: TestClient, app: Connection
) -> None:
    set_org(app, OTHER)
    app.execute(
        text(
            "INSERT INTO member (organization_id, email, display_name, org_role, joined_at) "
            "VALUES (:o, 'dev@demo.example', '겸직', 'viewer', now())"
        ),
        {"o": str(OTHER)},
    )
    res = login(entra, make_token("dev@demo.example"))
    assert res.status_code == 409 and res.json()["code"] == "organization_selection_required"
    assert str(DEMO) not in res.json()["message"] and str(OTHER) not in res.json()["message"]
    picked = login(entra, make_token("dev@demo.example"), organization_id=str(OTHER))
    assert picked.status_code == 200 and picked.json()["org_role"] == "viewer"
    assert picked.json()["organization_id"] == str(OTHER)


def test_platform_login_uses_platform_role_table(entra: TestClient) -> None:
    ok = entra.post(
        "/api/v1/auth/entra/login/platform",
        json={"id_token": make_token("operator@platform.example")},
    )
    assert ok.status_code == 200 and ok.json()["platform_roles"] == ["operator"]
    h = bearer(ok)
    assert entra.get("/api/v1/me", headers=h).json()["kind"] == "platform"
    # 회사 구성원이 플랫폼 로그인을 해도, 플랫폼 계정이 회사 API를 써도 같은 권한 모델
    member_on_platform = entra.post(
        "/api/v1/auth/entra/login/platform", json={"id_token": make_token()}
    )
    assert member_on_platform.status_code == 401
    assert entra.get("/api/v1/targets", headers=h).status_code == 403


def test_modes_do_not_cross(
    entra: TestClient, api: TestClient, login: Callable[[str], dict[str, str]]
) -> None:
    # entra 모드에서 dev 로그인 경로는 없다
    r = entra.post("/api/v1/auth/dev-login", json={"email": "security@demo.example"})
    assert r.status_code == 404
    assert (
        entra.post(
            "/api/v1/auth/dev-login/platform", json={"email": "operator@platform.example"}
        ).status_code
        == 404
    )
    # dev 모드에서 entra 로그인 경로는 없다
    assert login_status(api, make_token()) == 404
    # dev 세션 토큰은 entra 모드에서 통하지 않는다(발급자가 다르다)
    dev_header = login("security@demo.example")
    assert entra.get("/api/v1/me", headers=dev_header).status_code == 401
    # entra 세션 토큰은 dev 모드에서 통하지 않는다
    assert api.get("/api/v1/me", headers=bearer(login_ok(entra))).status_code == 401


def login_status(c: TestClient, token: str) -> int:
    return login(c, token).status_code


def login_ok(c: TestClient) -> Any:
    return login(c, make_token())


def _invite_token(mailer: FakeMailer) -> str:
    match = re.search(r"token=([\w.\-]+)", mailer.sent[-1][2])
    assert match
    return match.group(1)


def test_invitation_accept_requires_matching_entra_identity(
    entra: TestClient, mailer: FakeMailer
) -> None:
    admin = bearer(login(entra, make_token()))
    res = entra.post(
        "/api/v1/members/invite",
        headers=admin,
        json={"email": "newbie@demo.example", "org_role": "editor"},
    )
    assert res.status_code == 201
    invite = _invite_token(mailer)
    accept = "/api/v1/invitations/accept"
    # 메일 링크만으로는 수락되지 않는다
    assert entra.post(accept, json={"token": invite}).status_code == 401
    # 다른 사람의 Entra 신원으로는 수락되지 않는다
    other = entra.post(accept, json={"token": invite, "id_token": make_token("dev@demo.example")})
    assert other.status_code == 401
    # 위조 토큰도 거부
    forged = entra.post(
        accept,
        json={"token": invite, "id_token": make_token("newbie@demo.example", key=_OTHER_KEY)},
    )
    assert forged.status_code == 401
    ok = entra.post(accept, json={"token": invite, "id_token": make_token("Newbie@demo.example")})
    assert ok.status_code == 200 and ok.json()["org_role"] == "editor"
    assert ok.json()["organization_id"] == str(DEMO)
    assert entra.get("/api/v1/me", headers=bearer(ok)).status_code == 200
    assert login(entra, make_token("newbie@demo.example")).status_code == 200
    # 같은 초대를 다시 수락할 수 없다
    again = entra.post(
        accept, json={"token": invite, "id_token": make_token("newbie@demo.example")}
    )
    assert again.status_code == 409


def test_session_role_is_rechecked_against_db(entra: TestClient, app: Connection) -> None:
    h = bearer(login(entra, make_token("dev@demo.example")))
    set_org(app, DEMO)
    app.execute(text("UPDATE member SET org_role='viewer' WHERE email='dev@demo.example'"))
    me = entra.get("/api/v1/me", headers=h).json()
    assert me["org_role"] == "viewer"


# ---- JWKS 캐시·장애 (PyJWKClient 를 그대로 쓰고 네트워크 대신 fetch 만 바꾼다) ----


def _jwks(*pairs: tuple[str, Any]) -> dict[str, Any]:
    keys = []
    for kid, private in pairs:
        jwk = jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
        keys.append({**jwk, "kid": kid, "use": "sig", "alg": "RS256"})
    return {"keys": keys}


def _verifier_with_client(
    monkeypatch: pytest.MonkeyPatch, sets: list[Any]
) -> tuple[Any, list[int]]:
    calls: list[int] = []

    def fake_fetch(self: Any) -> Any:
        calls.append(1)
        current = sets[min(len(calls), len(sets)) - 1]
        if isinstance(current, Exception):
            raise current
        self.jwk_set_cache.put(current)
        self._last_successful_fetch = time.monotonic()
        return current

    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", fake_fetch)
    return EntraTokenVerifier.from_settings(entra_settings()), calls


def test_jwks_is_cached_across_verifications(monkeypatch: pytest.MonkeyPatch) -> None:
    verifier, calls = _verifier_with_client(monkeypatch, [_jwks((KID, _KEY))])
    for _ in range(3):
        assert verifier.verify(make_token()).email == "security@demo.example"
    assert len(calls) == 1


def test_unknown_kid_is_rejected_and_refetch_is_rate_limited(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verifier, calls = _verifier_with_client(monkeypatch, [_jwks(("other-kid", _KEY))])
    for _ in range(5):  # 모르는 kid 로 계속 두드려도 JWKS 서버를 매번 호출하지 않는다
        with pytest.raises(Exception) as exc:  # noqa: PT011
            verifier.verify(make_token())
        assert getattr(exc.value, "status_code", None) == 401
    assert len(calls) <= 2


def test_jwks_outage_is_503_not_401(monkeypatch: pytest.MonkeyPatch) -> None:
    verifier, _ = _verifier_with_client(monkeypatch, [jwt.PyJWKClientConnectionError("down")])
    with pytest.raises(Exception) as exc:  # noqa: PT011
        verifier.verify(make_token())
    assert exc.value.status_code == 503 and exc.value.code == "identity_provider_unavailable"  # type: ignore[attr-defined]


def test_key_rotation_new_kid_accepted_after_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jwt.PyJWKClient, "__init__", _no_cooldown_init(jwt.PyJWKClient.__init__))
    verifier, calls = _verifier_with_client(
        monkeypatch, [_jwks(("old", _OTHER_KEY)), _jwks(("old", _OTHER_KEY), (KID, _KEY))]
    )
    assert verifier.verify(make_token()).email == "security@demo.example"
    assert len(calls) == 2


def _no_cooldown_init(orig: Callable[..., None]) -> Callable[..., None]:
    def init(self: Any, *a: Any, **kw: Any) -> None:
        kw["cooldown_duration"] = 0
        orig(self, *a, **kw)

    return init


def test_entra_error_does_not_leak_token_or_email(
    entra: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    token = make_token("secret.person@demo.example", key=_OTHER_KEY)
    with caplog.at_level("DEBUG"):
        res = login(entra, token)
    blob = res.text + " ".join(r.getMessage() + str(r.__dict__) for r in caplog.records)
    assert token not in blob and "secret.person" not in blob


def test_default_issuer_and_jwks_url_shape() -> None:
    from app.config import entra_jwks_url

    s = entra_settings()
    assert entra_issuer(s) == f"https://{TENANT}.ciamlogin.com/{TENANT}/v2.0"
    assert entra_jwks_url(s) == f"https://contoso.ciamlogin.com/{TENANT}/discovery/v2.0/keys"
    custom = entra_settings(entra_issuer="https://x.example/v2.0", entra_jwks_url="https://x/keys")
    assert entra_issuer(custom) == "https://x.example/v2.0"


def test_non_ascii_email_is_rejected_not_case_folded() -> None:
    """`str.lower()` 가 비ASCII 를 ASCII 로 접는 사례(켈빈 기호 K → k)를 이메일 신원으로 받지 않는다."""
    assert "\u212a".lower() == "k"  # 전제 확인: 거부하지 않으면 ASCII 이메일과 같아진다
    verifier = build_verifier()
    with pytest.raises(ApiError):
        verifier.verify(make_token("\u212aim@demo.example"))
    assert verifier.verify(make_token("Kim@Demo.example")).email == "kim@demo.example"
