"""진척·요구사항·제외·기한·작업 (AC-TRK-03~06, AC-TRK-04-2)."""

from collections.abc import Callable
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from tests.db.conftest import DEMO, M_ADMIN, set_org
from tests.helpers import make_settings

Login = Callable[[str], dict[str, str]]


def _tc(api: TestClient, h: dict[str, str], target: str, code: str) -> dict:
    items = api.get(f"/api/v1/targets/{target}/controls?limit=500", headers=h).json()["items"]
    return next(i for i in items if i["control_code"] == code)


def _groups(api: TestClient, h: dict[str, str], target: str) -> dict[str, dict]:
    prog = api.get(f"/api/v1/targets/{target}/progress", headers=h).json()
    return {g["group_code"]: g for g in prog["groups"]}


@pytest.mark.ac("AC-TRK-04-1")
def test_seed_progress_numbers(api: TestClient, login: Login) -> None:
    h = login("viewer@demo.example")
    sdla = api.get("/api/v1/targets/T-SDLA/progress", headers=h).json()
    assert (sdla["progress_pct"], sdla["gap_count"]) == (38.3, 29)
    sl2 = api.get("/api/v1/targets/T-IS2000-SL2/progress", headers=h).json()
    assert (sl2["progress_pct"], sl2["gap_count"], sl2["target_code"]) == (20.8, 42, "T-IS2000-SL2")
    by_id = api.get(f"/api/v1/targets/{sl2['target_id']}/progress", headers=h).json()
    assert by_id["progress_pct"] == 20.8
    groups = _groups(api, h, "T-IS2000-SL2")
    assert set(groups) == {f"FR{i}" for i in range(1, 8)}
    assert sum(g["total"] for g in groups.values()) == sl2["total"]
    assert sum(g["done"] for g in groups.values()) == sl2["done"]
    assert groups["FR1"]["excluded"] == 0 and groups["FR2"]["excluded"] == 1
    dash = api.get("/api/v1/dashboard", headers=h).json()
    nums = {t["target_code"]: (t["progress_pct"], t["gap_count"]) for t in dash["targets"]}
    assert nums == {"T-SDLA": (38.3, 29), "T-IS2000-SL2": (20.8, 42)}
    assert "pending_approval_count" in dash["targets"][0] and "due_soon_count" in dash["targets"][0]


@pytest.mark.ac("AC-TRK-05-1")
def test_sl_matrix_fr1_to_fr7(api: TestClient, login: Login) -> None:
    prog = api.get("/api/v1/targets/T-IS2000-SL2/progress", headers=login("viewer@demo.example"))
    matrix = prog.json()["matrix"]
    assert matrix["kind"] == "SL"
    rows = {r["group_code"]: r for r in matrix["rows"]}
    assert list(rows) == [f"FR{i}" for i in range(1, 8)]
    assert all((r["level_target"], r["level_achieved"]) == (2, 1) for r in rows.values())


@pytest.mark.ac("AC-TRK-05-2")
def test_ml_matrix_for_4_1_target(api: TestClient, login: Login) -> None:
    prog = api.get("/api/v1/targets/T-SDLA/progress", headers=login("viewer@demo.example")).json()
    assert prog["matrix"]["kind"] == "ML"
    rows = prog["matrix"]["rows"]
    areas = {"DM", "SD", "SG", "SI", "SM", "SR", "SUM", "SVV"}
    assert {r["group_code"] for r in rows} == areas
    assert all((r["level_target"], r["level_achieved"]) == (2, 1) for r in rows)


@pytest.mark.ac("AC-TRK-03-1")
def test_editor_updates_requirement_and_appends_audit(
    api: TestClient, login: Login, app: Connection
) -> None:
    ed = login("dev@demo.example")
    row = _tc(api, ed, "T-SDLA", "SVV-4")
    assert row["status"] == "not_started" and row["owner_member_id"]
    res = api.patch(
        f"/api/v1/target-controls/{row['target_control_id']}",
        headers=ed,
        json={"status": "in_progress", "due_date": "2027-02-01", "owner_member_id": M_ADMIN},
    )
    assert res.status_code == 200, res.text
    got = res.json()
    assert (got["status"], got["due_date"], got["owner_member_id"]) == (
        "in_progress",
        "2027-02-01",
        M_ADMIN,
    )
    assert got["control_code"] == "SVV-4" and got["target_code"] == "T-SDLA"
    assert "owner_name" not in got and "email" not in got
    set_org(app, DEMO)
    n = app.execute(
        text(
            "SELECT count(*) FROM audit_event WHERE action='target_control.update' AND object_id=:i"
        ),
        {"i": row["target_control_id"]},
    ).scalar()
    assert n == 1
    # excluded 직접 설정 불가, 잘못된 값 거부, 없는 담당자 거부
    url = f"/api/v1/target-controls/{row['target_control_id']}"
    assert api.patch(url, headers=ed, json={"status": "excluded"}).status_code == 422
    assert api.patch(url, headers=ed, json={"status": "weird"}).status_code == 422
    other_member = "00000000-0000-0000-0000-0000000b0001"
    assert api.patch(url, headers=ed, json={"owner_member_id": other_member}).status_code == 404
    done = api.patch(url, headers=ed, json={"status": "done"}).json()
    assert done["status"] == "done" and done["level_achieved"] == done["level_target"]
    g = _groups(api, ed, "T-SDLA")["SVV"]
    assert g["done"] >= 1


@pytest.mark.ac("AC-TRK-03-1")
def test_task_crud_with_audit(api: TestClient, login: Login, app: Connection) -> None:
    ed = login("dev@demo.example")
    row = _tc(api, ed, "T-SDLA", "SVV-3")
    res = api.post(
        "/api/v1/tasks",
        headers=ed,
        json={
            "target": "T-SDLA",
            "target_control_id": row["target_control_id"],
            "title": "시험 보고서 보완",
            "assignee_member_id": M_ADMIN,
            "due_date": "2026-12-15",
        },
    )
    assert res.status_code == 201, res.text
    task = res.json()
    assert task["target_code"] == "T-SDLA" and task["control_code"] == "SVV-3"
    assert task["source"] == "user" and task["created_by"]
    tid = task["task_id"]
    listing = api.get("/api/v1/tasks?target=T-SDLA", headers=ed).json()["items"]
    assert [t["task_id"] for t in listing] == [tid]
    upd = api.patch(f"/api/v1/tasks/{tid}", headers=ed, json={"done": True, "title": "완료"})
    assert upd.status_code == 200 and upd.json()["done_at"] and upd.json()["title"] == "완료"
    assert api.delete(f"/api/v1/tasks/{tid}", headers=ed).status_code == 200
    assert api.get(f"/api/v1/tasks/{tid}", headers=ed).status_code == 404
    set_org(app, DEMO)
    acts = (
        app.execute(text("SELECT action FROM audit_event WHERE object_type='task' ORDER BY id"))
        .scalars()
        .all()
    )
    assert acts == ["task.create", "task.update", "task.delete"]
    bad = api.post("/api/v1/tasks", headers=ed, json={"target": "T-SDLA", "title": " "})
    assert bad.status_code == 422


@pytest.mark.ac("AC-TRK-06-1")
def test_exclusion_without_reason_is_rejected_and_stores_nothing(
    api: TestClient, login: Login, app: Connection
) -> None:
    ed = login("dev@demo.example")
    row = _tc(api, ed, "T-IS2000-SL2", "CR 1.1")
    url = f"/api/v1/target-controls/{row['target_control_id']}/exclusion"
    for body in ({"action": "request"}, {"action": "request", "reason": "   "}):
        res = api.post(url, headers=ed, json=body)
        assert res.status_code in (400, 422) and res.json()["code"]
    assert api.post(url, headers=ed, json={"action": "bogus", "reason": "x"}).status_code == 422
    set_org(app, DEMO)
    r = app.execute(
        text("SELECT exclusion_reason, exclusion_requested_by FROM target_control WHERE id=:i"),
        {"i": row["target_control_id"]},
    ).one()
    assert r.exclusion_reason is None and r.exclusion_requested_by is None
    n = app.execute(
        text("SELECT count(*) FROM audit_event WHERE action LIKE 'exclusion.%'")
    ).scalar()
    assert n == 0


@pytest.mark.ac("AC-TRK-06-2")
def test_exclusion_request_then_admin_approval_recomputes_progress(
    api: TestClient, login: Login, app: Connection
) -> None:
    admin = login("security@demo.example")
    row = _tc(api, admin, "T-IS2000-SL2", "CR 1.12")
    assert row["group_code"] == "FR1" and row["status"] == "not_started"
    url = f"/api/v1/target-controls/{row['target_control_id']}/exclusion"
    before = _groups(api, admin, "T-IS2000-SL2")["FR1"]
    head = api.get("/api/v1/targets/T-IS2000-SL2/progress", headers=admin).json()
    assert (before["total"], before["excluded"]) == (13, 0)
    assert (head["done"], head["total"], head["progress_pct"]) == (11, 53, 20.8)
    reason = "해당 기능이 없는 구성 (시험용 사유)"
    # 승인할 요청이 없으면 거부, 요청은 editor 이상, 승인은 admin만
    assert (
        api.post(url, headers=admin, json={"action": "approve", "reason": reason}).status_code
        == 409
    )
    editor = login("dev@demo.example")
    req = api.post(url, headers=editor, json={"action": "request", "reason": reason})
    assert req.status_code == 200 and req.json()["exclusion_state"] == "requested"
    assert _groups(api, admin, "T-IS2000-SL2")["FR1"]["total"] == 13
    res = api.post(url, headers=editor, json={"action": "approve", "reason": reason})
    assert res.status_code == 403
    res = api.post(url, headers=admin, json={"action": "approve", "reason": reason})
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "excluded" and res.json()["applicable"] is False
    after = _groups(api, admin, "T-IS2000-SL2")["FR1"]
    assert (after["total"], after["excluded"]) == (12, 1)
    head2 = api.get("/api/v1/targets/T-IS2000-SL2/progress", headers=admin).json()
    assert (head2["done"], head2["total"], head2["progress_pct"]) == (11, 52, 21.2)
    set_org(app, DEMO)
    acts = (
        app.execute(
            text("SELECT action FROM audit_event WHERE action LIKE 'exclusion.%' ORDER BY id")
        )
        .scalars()
        .all()
    )
    assert acts == ["exclusion.request", "exclusion.approve"]
    patch = api.patch(
        f"/api/v1/target-controls/{row['target_control_id']}",
        headers=admin,
        json={"status": "done"},
    )
    assert patch.status_code == 409


def test_same_admin_may_request_and_approve_and_reject_clears(
    api: TestClient, login: Login
) -> None:
    admin = login("security@demo.example")
    a = _tc(api, admin, "T-IS2000-SL2", "CR 1.2")["target_control_id"]
    b = _tc(api, admin, "T-IS2000-SL2", "CR 1.3")["target_control_id"]
    reason = "사유"
    for tc in (a, b):
        url = f"/api/v1/target-controls/{tc}/exclusion"
        assert (
            api.post(url, headers=admin, json={"action": "request", "reason": reason}).status_code
            == 200
        )
    ok = api.post(
        f"/api/v1/target-controls/{a}/exclusion",
        headers=admin,
        json={"action": "approve", "reason": reason},
    )
    assert ok.status_code == 200 and ok.json()["status"] == "excluded"
    rej = api.post(
        f"/api/v1/target-controls/{b}/exclusion",
        headers=admin,
        json={"action": "reject", "reason": "근거 부족"},
    )
    assert rej.status_code == 200 and rej.json()["applicable"] is True
    assert rej.json()["exclusion_state"] is None


@pytest.mark.ac("AC-TRK-04-2")
def test_deadlines_use_server_today(make_client: Callable[..., TestClient], login: Login) -> None:
    client = make_client(make_settings(copilot_today_override=date(2026, 12, 10)))
    h = login("viewer@demo.example")
    res = client.get("/api/v1/deadlines?days=14", headers=h)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["today"] == "2026-12-10" and body["days"] == 14
    got = [(i["control_code"], i["due_date"]) for i in body["items"]]
    assert sorted(got) == sorted(
        [
            ("SVV-3", "2026-12-18"),
            ("CR 1.7", "2026-12-20"),
            ("SVV-4", "2026-12-20"),
            ("SM-6", "2026-12-24"),
        ]
    )
    assert got[0] == ("SVV-3", "2026-12-18") and got[-1] == ("SM-6", "2026-12-24")
    assert {i["target_code"] for i in body["items"]} == {"T-SDLA", "T-IS2000-SL2"}
    assert all(i["kind"] == "target_control" for i in body["items"])
    only = client.get("/api/v1/deadlines?days=14&target=T-SDLA", headers=h).json()["items"]
    assert {i["target_code"] for i in only} == {"T-SDLA"} and len(only) == 3
    dash = client.get("/api/v1/dashboard", headers=h).json()
    assert dash["today"] == "2026-12-10" and dash["deadline_window_days"] == 14
    assert {t["target_code"]: t["due_soon_count"] for t in dash["targets"]} == {
        "T-SDLA": 3,
        "T-IS2000-SL2": 1,
    }
    assert client.get("/api/v1/deadlines?days=0", headers=h).status_code == 422
    # 기준일이 지나 있으면 기한 임박 목록이 달라진다(서버 값이 기준)
    later = make_client(make_settings(copilot_today_override=date(2027, 1, 1)))
    items = later.get("/api/v1/deadlines?days=14", headers=h).json()["items"]
    assert {i["control_code"] for i in items} == {"SM-9", "CR 1.11", "CR 3.4", "SUM-5"}


def test_gap_list_and_filters(api: TestClient, login: Login) -> None:
    h = login("viewer@demo.example")
    res = api.get("/api/v1/targets/T-IS2000-SL2/controls?gap=true&limit=500", headers=h).json()
    assert len(res["items"]) == 42 and res["total"] == 42
    fr1 = api.get("/api/v1/targets/T-IS2000-SL2/controls?group=FR1&limit=500", headers=h).json()
    assert {i["group_code"] for i in fr1["items"]} == {"FR1"}
    first = fr1["items"][0]
    assert {"linked_evidence_count", "approved_evidence_count", "title_ko", "target_code"} <= set(
        first
    )
