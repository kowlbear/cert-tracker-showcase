"""M5 1회차 검토 반영: 본문 상한, outbox 이름, 파일 이름 비기록, 체인 모양·변조, 타사 404, 다운로드 형식."""

import hashlib
from collections.abc import Callable, Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session

from app.services.audit_service import summarize_chain, verify_chain
from app.services.authz import Principal
from tests.db.conftest import DEMO, M_ADMIN, OTHER, make_engine, set_org
from tests.helpers import make_settings

Login = Callable[[str], dict[str, str]]


def _client(make_client: Callable[..., TestClient], **settings: object) -> TestClient:
    return make_client(make_settings(**settings))


def _hdr(api: TestClient, email: str) -> dict[str, str]:
    res = api.post("/api/v1/auth/dev-login", json={"email": email})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_oversized_body_is_rejected_before_auth(make_client: Callable[..., TestClient]) -> None:
    api = _client(make_client, max_upload_bytes=1000)
    big = b"x" * 200_000
    # (a) Content-Length가 상한을 넘으면 본문을 읽지 않고 413. 인증 헤더가 없어도 401이 아니라 413
    res = api.post(
        "/api/v1/evidence", files={"file": ("a.bin", big)}, data={"title": "t", "type": "record"}
    )
    assert res.status_code == 413 and res.json()["code"] == "payload_too_large"
    assert res.json()["request_id"] and res.headers["x-request-id"] == res.json()["request_id"]

    # (b) Content-Length 없이(chunked) 보내도 받은 바이트가 상한을 넘으면 끊고 413
    def chunks() -> Iterator[bytes]:
        for _ in range(100):
            yield b"y" * 2000

    res = api.post(
        "/api/v1/evidence",
        content=chunks(),
        headers={"content-type": "multipart/form-data; boundary=zzz"},
    )
    assert res.status_code == 413 and res.headers["x-request-id"]
    # 상한 이하는 통과(인증이 없으니 401)
    small = api.post(
        "/api/v1/evidence",
        files={"file": ("a.bin", b"x" * 100)},
        data={"title": "t", "type": "record"},
    )
    assert small.status_code == 401
    # 업로드 경로가 아닌 요청은 넉넉한 기본 상한
    assert api.post("/api/v1/auth/dev-login", json={"email": "dev@demo.example"}).status_code == 200


def test_outbox_names_and_no_filename_in_logs(
    api: TestClient, login: Login, app: Connection
) -> None:
    editor, admin = login("dev@demo.example"), login("security@demo.example")
    secret_name = "홍길동_개인파일.PDF"  # noqa: S105 - 비밀번호 아님
    ev = api.post(
        "/api/v1/evidence",
        headers=editor,
        data={"title": "이름 비기록 시험", "type": "record"},
        files={"file": (secret_name, b"body", "application/pdf")},
    ).json()
    vid = ev["versions"][0]["version_id"]
    url = f"/api/v1/evidence-versions/{vid}/review"
    api.post(url, headers=editor, json={"action": "submit"})
    api.post(url, headers=admin, json={"action": "reject", "comment": "보완"})
    set_org(app, DEMO)
    rows = app.execute(
        text(
            "select type, payload::text from outbox_event where payload->>'evidence_code' = :c order by created_at, id"
        ),
        {"c": ev["evidence_code"]},
    ).all()
    assert sorted(r[0] for r in rows) == [
        "evidence.created",
        "evidence.rejected",
        "evidence.review_requested",
    ]
    audit_rows = app.execute(
        text("select payload::text from audit_event where payload->>'evidence_code' = :c"),
        {"c": ev["evidence_code"]},
    ).all()
    blob = " ".join(r[0] for r in rows) + " ".join(r[0] for r in audit_rows)
    assert "홍길동" not in blob and "개인파일" not in blob
    assert '"file_ext": "pdf"' in blob and '"size_bytes": 4' in blob
    # 감사 action 이름은 그대로
    actions = [
        e["action"]
        for e in api.get(f"/api/v1/audit?object_id={ev['evidence_code']}", headers=admin).json()[
            "items"
        ]
    ]
    assert actions == ["evidence.created", "evidence.submitted", "evidence.rejected"]


def test_download_content_type_allow_list(api: TestClient, login: Login) -> None:
    editor = login("dev@demo.example")
    sent = {"application/pdf": "application/pdf", "text/html": "application/octet-stream"}
    for given, expected in sent.items():
        data = f"body-{given}".encode()
        ev = api.post(
            "/api/v1/evidence",
            headers=editor,
            data={"title": f"형식 {given}", "type": "record"},
            files={"file": ("f.bin", data, given)},
        ).json()
        res = api.get(
            f"/api/v1/evidence-versions/{ev['versions'][0]['version_id']}/file", headers=editor
        )
        assert res.status_code == 200 and res.content == data
        assert res.headers["content-type"] == expected
        assert res.headers["x-content-sha256"] == hashlib.sha256(data).hexdigest()


def test_other_company_approvals_and_unlink_are_404(
    api: TestClient, login: Login, app: Connection
) -> None:
    set_org(app, OTHER)
    other_ev = app.execute(
        text("select id from evidence where organization_id = :o"), {"o": str(OTHER)}
    ).scalar_one()
    admin = login("security@demo.example")
    res = api.get(f"/api/v1/audit/approvals?evidence={other_ev}", headers=admin)
    assert res.status_code == 404
    res = api.get(f"/api/v1/audit/approvals/export?evidence={other_ev}", headers=admin)
    assert res.status_code == 404
    res = api.delete(
        f"/api/v1/evidence/{other_ev}/links?target_control_id={uuid4()}", headers=admin
    )
    assert res.status_code == 404


@pytest.mark.ac("AC-EVD-03-2")
def test_summarize_chain_detects_forks_and_multiple_heads() -> None:
    rows = [{"n": i, "id": i, "hash": f"h{i}", "expect": f"h{i}"} for i in range(1, 5)]
    assert summarize_chain(4, rows, heads=1, forks=0)["valid"] is True
    forked = summarize_chain(4, rows, heads=1, forks=1)  # 같은 hash_prev를 가진 행이 둘
    assert forked["valid"] is False and forked["forks"] == 1 and forked["bad"] == 0
    two_heads = summarize_chain(4, rows, heads=2, forks=0)  # hash_prev IS NULL 행이 둘
    assert two_heads["valid"] is False and two_heads["heads"] == 2
    assert summarize_chain(0, [], heads=0, forks=0)["valid"] is True
    assert summarize_chain(3, [], heads=0, forks=0)["valid"] is False  # 머리가 없다


@pytest.fixture
def migrator_engine(test_db: str) -> Iterator[Engine]:
    """테스트 준비 전용 소유자 연결(tracker_test_api 안에서만). 앱 코드와 무관. 테스트마다 만들고 끝에 dispose한다(열린 연결이 남으면 pilot 템플릿 복제가 막힌다)."""
    engine = make_engine("migrator", test_db)
    yield engine
    engine.dispose()


@pytest.mark.ac("AC-EVD-03-2")
def test_chain_verification_detects_tampered_row(migrator_engine: Engine) -> None:
    principal = Principal("member", M_ADMIN, DEMO, "admin")
    with migrator_engine.connect() as conn:
        trans = conn.begin()
        try:
            with Session(bind=conn) as session:
                assert verify_chain(session, principal)["valid"] is True
                # 준비용: UPDATE 거부 트리거를 이 트랜잭션에서만 끄고 한 행의 payload를 바꾼다
                conn.execute(text("ALTER TABLE audit_event DISABLE TRIGGER trg_audit_no_update"))
                victim = conn.execute(
                    text(
                        "select id from audit_event where organization_id = :o order by id offset 3 limit 1"
                    ),
                    {"o": str(DEMO)},
                ).scalar_one()
                conn.execute(
                    text(
                        "update audit_event set payload = payload || '{\"tampered\": true}' where id = :i"
                    ),
                    {"i": victim},
                )
                result = verify_chain(session, principal)
            assert result["valid"] is False and result["bad"] == 1
            assert result["first_bad_id"] == victim and result["unlinked"] == 0
        finally:
            trans.rollback()  # DDL도 함께 되돌아간다
    with migrator_engine.connect() as conn:
        left = conn.execute(
            text("select count(*) from audit_event where payload ? 'tampered'")
        ).scalar_one()
        assert left == 0
