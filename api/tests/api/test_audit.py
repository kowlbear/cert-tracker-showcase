"""감사 로그 조회·CSV·체인 검증·승인 이력 (AC-EVD-03-2·3)."""

import csv
import io
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db.session import org_session
from app.services import audit_service
from app.services.audit_service import _csv_cell, summarize_chain
from app.services.authz import Principal
from tests.db.conftest import DEMO, M_ADMIN

Login = Callable[[str], dict[str, str]]


def _approved_flow(api: TestClient, editor: dict[str, str], admin: dict[str, str]) -> dict:
    ev = api.post(
        "/api/v1/evidence",
        headers=editor,
        data={"title": "감사 시험 증적", "type": "record"},
        files={"file": ("a.txt", b"audit flow", "text/plain")},
    ).json()
    url = f"/api/v1/evidence-versions/{ev['versions'][0]['version_id']}/review"
    api.post(url, headers=editor, json={"action": "submit"})
    api.post(url, headers=admin, json={"action": "approve", "comment": "=SUM(A1) 확인"})
    return ev


@pytest.mark.ac("AC-EVD-03-2")
def test_verify_chain_on_seed_and_after_writes(api: TestClient, login: Login) -> None:
    admin = login("security@demo.example")
    seed = api.get("/api/v1/audit/verify", headers=admin).json()
    assert seed["valid"] is True and seed["bad"] == 0 and seed["unlinked"] == 0
    assert seed["total"] >= 17 and seed["linked"] == seed["total"] and seed["timezone"] == "UTC"
    _approved_flow(api, login("dev@demo.example"), admin)
    after = api.get("/api/v1/audit/verify", headers=admin).json()
    assert after["valid"] is True and after["total"] == seed["total"] + 3
    assert (
        login("dev@demo.example")
        and api.get("/api/v1/audit/verify", headers=login("dev@demo.example")).status_code == 403
    )


@pytest.mark.ac("AC-EVD-03-2")
def test_summarize_chain_detects_tampering_and_gaps() -> None:
    rows = [{"n": i, "id": 100 + i, "hash": f"h{i}", "expect": f"h{i}"} for i in range(1, 6)]
    assert summarize_chain(5, rows)["valid"] is True
    tampered = [dict(r) for r in rows]
    tampered[2]["expect"] = "different"  # 3번째 행의 내용이 바뀐 것처럼
    out = summarize_chain(5, tampered)
    assert out["valid"] is False and out["bad"] == 1 and out["first_bad_id"] == 103
    missing = summarize_chain(6, rows)  # 체인에 이어지지 않는 행(삭제·끼워 넣기)
    assert missing["valid"] is False and missing["unlinked"] == 1 and missing["bad"] == 0
    assert summarize_chain(0, [])["valid"] is True


def test_audit_list_filters_and_scope(api: TestClient, login: Login) -> None:
    admin = login("security@demo.example")
    ev = _approved_flow(api, login("dev@demo.example"), admin)
    code = ev["evidence_code"]
    by_code = api.get(f"/api/v1/audit?object_id={code}&object_type=evidence", headers=admin)
    by_id = api.get(f"/api/v1/audit?object_id={ev['evidence_id']}", headers=admin)
    assert by_code.json()["items"] == by_id.json()["items"]
    assert [e["action"] for e in by_code.json()["items"]] == [
        "evidence.created",
        "evidence.submitted",
        "evidence.approved",
    ]
    only = api.get("/api/v1/audit?action=evidence.approved&limit=500", headers=admin).json()
    assert only["items"] and {e["action"] for e in only["items"]} == {"evidence.approved"}
    pre = api.get(f"/api/v1/audit?action=evidence.&object_id={code}", headers=admin).json()
    assert len(pre["items"]) == 3
    future = api.get("/api/v1/audit?since=2999-01-01T00:00:00Z", headers=admin).json()
    assert future["items"] == []
    flat = str(by_code.json())
    assert "dev@demo" not in flat and "이개발" not in flat  # 이름·이메일 없음
    # 다른 회사 관리자는 자기 회사 로그만 본다
    other = login("admin@other.example")
    mine = api.get("/api/v1/audit?limit=1000", headers=other).json()["items"]
    assert all(e["object_id"] != ev["evidence_id"] for e in mine)
    assert api.get("/api/v1/audit/verify", headers=other).json()["valid"] is True
    by_uuid = api.get(f"/api/v1/audit?object_id={ev['evidence_id']}", headers=other)
    assert by_uuid.json()["items"] == []


def test_audit_has_no_write_paths(api: TestClient, login: Login) -> None:
    admin = login("security@demo.example")
    for path in ("/api/v1/audit", "/api/v1/audit/verify", "/api/v1/audit/export"):
        for method in ("post", "put", "patch", "delete"):
            res = getattr(api, method)(path, headers=admin)
            assert res.status_code == 405, (method, path, res.status_code)


def test_audit_csv_export(api: TestClient, login: Login) -> None:
    admin = login("security@demo.example")
    _approved_flow(api, login("dev@demo.example"), admin)
    res = api.get("/api/v1/audit/export?action=evidence.approved", headers=admin)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    assert "attachment" in res.headers["content-disposition"]
    text_ = res.content.decode("utf-8")
    assert text_.startswith("﻿")
    rows = list(csv.reader(io.StringIO(text_.lstrip("﻿"))))
    assert rows[0] == [
        "id", "at_utc", "actor_kind", "actor_member_id", "action", "object_type",
        "object_id", "object_code", "object_version", "hash_prev", "hash", "payload_json",
    ]  # fmt: skip
    last = dict(zip(rows[0], rows[-1], strict=True))
    assert last["action"] == "evidence.approved" and last["actor_member_id"] == M_ADMIN
    assert len(last["hash"]) == 64 and last["object_code"].startswith("EV-")
    assert "=SUM" in last["payload_json"] and not last["payload_json"].startswith("=")
    assert api.get("/api/v1/audit/export", headers=login("dev@demo.example")).status_code == 403


def test_csv_cell_blocks_formula_injection() -> None:
    assert _csv_cell("=1+1") == "'=1+1"
    assert _csv_cell("@x") == "'@x" and _csv_cell("-1") == "'-1" and _csv_cell("+1") == "'+1"
    assert _csv_cell("plain") == "plain" and _csv_cell(None) == ""


@pytest.mark.ac("AC-EVD-03-3")
def test_approval_history_and_csv(api: TestClient, login: Login) -> None:
    viewer = login("viewer@demo.example")
    ev = _approved_flow(api, login("dev@demo.example"), login("security@demo.example"))
    code = ev["evidence_code"]
    hist = api.get(f"/api/v1/audit/approvals?evidence={code}", headers=viewer)
    assert hist.status_code == 200  # 구성원 누구나
    items = hist.json()["items"]
    assert [(i["decision"], i["version"]) for i in items] == [("submitted", 1), ("approved", 1)]
    approved = items[-1]
    assert approved["actor_member_id"] == M_ADMIN and approved["at"].endswith("+00:00")
    assert approved["evidence_code"] == code and approved["comment"] == "=SUM(A1) 확인"
    seed = api.get("/api/v1/audit/approvals?decision=approved&limit=500", headers=viewer).json()
    assert {i["evidence_code"] for i in seed["items"]} >= {"EV-0001", "EV-0002", code}
    csv_res = api.get(f"/api/v1/audit/approvals/export?evidence={code}", headers=viewer)
    assert csv_res.status_code == 200 and csv_res.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(csv_res.content.decode("utf-8").lstrip("﻿"))))
    assert rows[0][:5] == ["evidence_code", "version", "version_id", "stage", "decision"]
    assert rows[-1][0] == code and rows[-1][4] == "approved" and rows[-1][5] == M_ADMIN
    assert rows[-1][7] == "'=SUM(A1) 확인"  # 수식 주입 방지


def test_audit_trail_service_for_tools(factory: sessionmaker) -> None:
    principal = Principal("member", M_ADMIN, DEMO, "viewer")
    with org_session(DEMO, factory) as session:
        trail = audit_service.get_audit_trail(session, principal, "evidence", "EV-0001")
    assert [e["action"] for e in trail["events"]] == ["evidence.submitted", "evidence.approved"]
    assert all(e["actor"].startswith("{{member:") for e in trail["events"])
