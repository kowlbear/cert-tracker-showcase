"""GET /api/v1/auth/config: 로그인 화면용 공개 설정. 비밀·내부 주소가 없어야 한다."""

import json

from fastapi.testclient import TestClient

from app.main import create_app
from tests.helpers import TEST_SIGNING_KEY, make_settings

TENANT = "11111111-2222-3333-4444-555555555555"


def _client(**kw: object) -> TestClient:
    return TestClient(create_app(make_settings(**kw)), raise_server_exceptions=False)


def test_dev_mode_has_no_entra_values() -> None:
    res = _client(entra_tenant_subdomain="contoso", entra_client_id="cid").get(
        "/api/v1/auth/config"
    )
    assert res.status_code == 200
    assert res.json() == {"mode": "dev", "entra": None, "demo_notice": False}
    assert res.headers["X-Request-Id"]
    assert res.headers["Cache-Control"] == "no-store"


def test_demo_notice_is_off_by_default_and_on_when_set() -> None:
    assert _client().get("/api/v1/auth/config").json()["demo_notice"] is False
    on = _client(demo_notice=True).get("/api/v1/auth/config")
    assert on.status_code == 200
    assert on.json() == {"mode": "dev", "entra": None, "demo_notice": True}


def test_entra_mode_returns_public_identifiers_only() -> None:
    client = _client(
        auth_mode="entra",
        entra_tenant_id=TENANT,
        entra_tenant_subdomain="contoso",
        entra_client_id="client-a, client-b",
        entra_issuer="https://issuer.example/v2.0",
        entra_jwks_url="https://keys.example/jwks",
    )
    res = client.get("/api/v1/auth/config")  # Authorization 없이 호출된다
    assert res.status_code == 200
    assert res.json() == {
        "mode": "entra",
        "entra": {
            "tenant_subdomain": "contoso",
            "client_id": "client-a",
            "authority": "https://contoso.ciamlogin.com/",
        },
        "demo_notice": False,
    }
    raw = json.dumps(res.json())
    for secret in (TEST_SIGNING_KEY, TENANT, "issuer.example", "keys.example"):
        assert secret not in raw


def test_entra_mode_without_subdomain_gives_no_entra_block() -> None:
    client = _client(
        auth_mode="entra",
        entra_tenant_id=TENANT,
        entra_client_id="cid",
        entra_jwks_url="https://keys.example/jwks",
    )
    assert client.get("/api/v1/auth/config").json() == {
        "mode": "entra",
        "entra": None,
        "demo_notice": False,
    }


def test_error_envelope_on_wrong_method() -> None:
    res = _client().post("/api/v1/auth/config")
    assert res.status_code == 405
    body = res.json()
    assert {"code", "message", "request_id"} <= set(body)
    assert res.headers["X-Request-Id"]
