import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.main import create_app
from tests.helpers import make_settings


@pytest.mark.ac("AC-DEV-01-2")
def test_healthz_200(client: TestClient) -> None:
    res = client.get("/healthz")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


@pytest.mark.ac("AC-DEV-01-3")
def test_me_without_token_401_error_envelope(client: TestClient) -> None:
    res = client.get("/api/v1/me")
    assert res.status_code == 401
    body = res.json()
    assert set(body) == {"code", "message", "request_id"}
    assert body["code"] == "unauthorized"
    assert body["request_id"] == res.headers["X-Request-Id"]


@pytest.mark.ac("AC-DEV-01-4")
def test_request_id_passthrough_and_issue(client: TestClient) -> None:
    res = client.get("/healthz", headers={"X-Request-Id": "req-abc-123"})
    assert res.headers["X-Request-Id"] == "req-abc-123"
    res = client.get("/api/v1/me", headers={"X-Request-Id": "req-abc-123"})
    assert res.json()["request_id"] == "req-abc-123"

    issued = client.get("/healthz").headers["X-Request-Id"]
    assert len(issued) >= 16
    assert client.get("/healthz").headers["X-Request-Id"] != issued


@pytest.mark.ac("AC-DEV-01-4")
def test_invalid_request_id_is_replaced(client: TestClient) -> None:
    res = client.get("/healthz", headers={"X-Request-Id": "bad id with spaces"})
    assert res.headers["X-Request-Id"] != "bad id with spaces"


@pytest.mark.ac("AC-DEV-01-3")
def test_not_found_and_validation_envelope(client: TestClient) -> None:
    res = client.get("/nope", headers={"X-Request-Id": "r1"})
    assert res.status_code == 404
    assert res.json() == {
        "code": "not_found",
        "message": "Not Found",
        "request_id": "r1",
    }

    router = APIRouter()

    @router.get("/t/{n}")
    async def _t(n: int) -> dict[str, int]:
        return {"n": n}

    app = create_app(make_settings())
    app.include_router(router)
    res = TestClient(app).get("/t/x", headers={"X-Request-Id": "r2"})
    assert res.status_code == 422
    assert res.json()["code"] == "validation_error"
    assert res.json()["request_id"] == "r2"


@pytest.mark.ac("AC-DEV-01-3")
def test_http_exception_headers_preserved(client: TestClient) -> None:
    res = client.post("/healthz", headers={"X-Request-Id": "r4"})
    assert res.status_code == 405
    assert "GET" in res.headers["Allow"]
    assert res.headers["X-Request-Id"] == "r4"
    assert res.json()["code"] == "method_not_allowed"


@pytest.mark.ac("AC-DEV-01-3")
def test_unhandled_exception_envelope() -> None:
    router = APIRouter()

    @router.get("/boom")
    async def _boom() -> None:
        raise RuntimeError("secret detail")

    app = create_app(make_settings())
    app.include_router(router)
    res = TestClient(app, raise_server_exceptions=False).get(
        "/boom", headers={"X-Request-Id": "r3"}
    )
    assert res.status_code == 500
    assert res.json() == {
        "code": "internal_error",
        "message": "서버 오류가 발생했습니다",
        "request_id": "r3",
    }
    assert res.headers["X-Request-Id"] == "r3"
    assert "secret detail" not in res.text


@pytest.mark.ac("AC-NFR-3")
def test_request_id_is_span_attribute() -> None:
    exporter = InMemorySpanExporter()
    app = create_app(make_settings(otel_enabled=True), span_exporter=exporter)
    TestClient(app).get("/api/v1/me", headers={"X-Request-Id": "trace-1"})
    spans = exporter.get_finished_spans()
    assert any(s.attributes and s.attributes.get("request.id") == "trace-1" for s in spans)
