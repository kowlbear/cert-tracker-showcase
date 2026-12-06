"""코파일럿 제안 확인·피드백 (M9: AC-AI-03-1·2, AC-AI-06-1, AC-ACC-01-4·5 해당분).

제안 pending 행은 proposal_service.create_proposal 로 직접 만든다(모델 호출 없음).
실제 PostgreSQL(app_user, RLS) 위에서 돌고, 동시성 테스트만 템플릿 복제 DB 를 따로 쓴다.
"""

import threading
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.orm import sessionmaker

from app.db.models import CopilotMessage, CopilotSession
from app.db.session import SessionFactory, org_session
from app.errors import ApiError
from app.services import proposal_service
from app.services.authz import Principal
from tests.db.conftest import (  # noqa: F401
    DEMO,
    M_ADMIN,
    OTHER,
    _recreate_db,
    make_engine,
    owner_engine,
    set_org,
)

Login = Callable[[str], dict[str, str]]
M_DEV = "00000000-0000-0000-0000-0000000a0002"
M_QA = "00000000-0000-0000-0000-0000000a0003"
M_VIEWER = "00000000-0000-0000-0000-0000000a0005"
M_OTHER_ADMIN = "00000000-0000-0000-0000-0000000b0001"
EMAIL = {
    M_ADMIN: "security@demo.example",
    M_DEV: "dev@demo.example",
    M_QA: "qa@demo.example",
    M_VIEWER: "viewer@demo.example",
}


def principal(member: str, role: str, org: uuid.UUID = DEMO) -> Principal:
    return Principal("member", member, org, role)


def new_session(api: TestClient, h: dict[str, str]) -> str:
    res = api.post("/api/v1/copilot/sessions", headers=h, json={})
    assert res.status_code == 201, res.text
    return res.json()["session_id"]


def task_payload(api: TestClient, h: dict[str, str], title: str = "M9 시험 작업") -> dict[str, Any]:
    target = api.get("/api/v1/targets/T-SDLA", headers=h).json()
    tc = api.get("/api/v1/targets/T-SDLA/controls?limit=500", headers=h).json()["items"][0]
    return {
        "schema": "copilot_proposal.task/v1",
        "request_id": "req-m9",
        "task_create": {
            "target": target["target_id"],
            "target_control_id": tc["target_control_id"],
            "title": title,
            "due_date": None,
        },
        "summary": {
            "target_code": "T-SDLA",
            "control_code": tc["control_code"],
            "title": title,
            "due_date": None,
        },
    }


def link_payload(api: TestClient, h: dict[str, str]) -> dict[str, Any]:
    ev = api.get("/api/v1/evidence/EV-0004", headers=h).json()
    linked = {
        x["target_control_id"]
        for x in api.get("/api/v1/evidence/EV-0004/links", headers=h).json()["links"]
    }
    controls = api.get("/api/v1/targets/T-SDLA/controls?limit=500", headers=h).json()["items"]
    tc = next(c for c in controls if c["target_control_id"] not in linked)
    return {
        "schema": "copilot_proposal.evidence_link/v1",
        "request_id": "req-m9",
        "evidence_id": ev["evidence_id"],
        "link_create": {"target_control_ids": [tc["target_control_id"]]},
        "summary": {
            "evidence_code": "EV-0004",
            "target_code": "T-SDLA",
            "control_code": tc["control_code"],
        },
    }


def make_proposal(
    factory: SessionFactory,
    member: str,
    role: str,
    session_id: str,
    kind: str,
    payload: dict[str, Any],
    org: uuid.UUID = DEMO,
) -> str:
    with org_session(org, factory) as s:
        out = proposal_service.create_proposal(
            s,
            principal(member, role, org),
            copilot_session_id=uuid.UUID(session_id),
            kind=kind,
            payload=payload,
            reason="시험 제안",
        )
    return out["proposal_id"]


def decide(api: TestClient, h: dict[str, str], pid: str, decision: str = "accept") -> Any:
    return api.post(
        f"/api/v1/copilot/proposals/{pid}/decision", headers=h, json={"decision": decision}
    )


def task_titles(api: TestClient, h: dict[str, str]) -> list[str]:
    return [t["title"] for t in api.get("/api/v1/tasks", headers=h).json()["items"]]


def audit_rows(app: Connection, action: str) -> list[Any]:
    set_org(app, DEMO)
    return list(
        app.execute(
            text(
                "SELECT actor_kind, actor_member_id::text, payload FROM audit_event "
                "WHERE action = :a ORDER BY at, id"
            ),
            {"a": action},
        )
    )


@pytest.mark.ac("AC-AI-03-1")
@pytest.mark.ac("AC-AI-03-2")
@pytest.mark.ac("AC-ACC-01-5")
def test_task_proposal_applies_only_after_accept(
    api: TestClient, login: Login, factory: SessionFactory, app: Connection
) -> None:
    h = login(EMAIL[M_DEV])
    sid = new_session(api, h)
    pid = make_proposal(factory, M_DEV, "editor", sid, "task", task_payload(api, h))
    assert "M9 시험 작업" not in task_titles(api, h)  # 확인 전에는 작업이 없다
    card = api.get(f"/api/v1/copilot/proposals/{pid}", headers=h).json()
    assert (card["status"], card["target_code"], card["kind"]) == ("pending", "T-SDLA", "task")
    assert card["result_id"] is None and card["request_id"] == "req-m9"
    pending = api.get(f"/api/v1/copilot/sessions/{sid}/proposals", headers=h).json()["items"]
    assert [p["proposal_id"] for p in pending] == [pid]

    res = decide(api, h, pid)
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["status"], body["decided_by"], body["result_type"]) == ("accepted", M_DEV, "task")
    tasks = api.get("/api/v1/tasks", headers=h).json()["items"]
    made = next(t for t in tasks if t["title"] == "M9 시험 작업")
    assert made["task_id"] == body["result_id"] and made["source"] == "copilot_proposal"
    assert made["created_by"] == M_DEV and made["target_code"] == "T-SDLA"
    created = [r for r in audit_rows(app, "task.create") if r[2].get("proposal_id") == pid]
    assert len(created) == 1
    assert created[0][0] == "member" and created[0][1] == M_DEV  # actor 는 확인한 사용자
    assert created[0][2]["source"] == "copilot_proposal"
    accepted = audit_rows(app, "copilot.proposal.accept")
    assert accepted[-1][1] == M_DEV and accepted[-1][2]["result_id"] == body["result_id"]
    assert api.get(f"/api/v1/copilot/sessions/{sid}/proposals", headers=h).json()["items"] == []
    assert decide(api, h, pid).status_code == 409  # 이중 확인
    assert task_titles(api, h).count("M9 시험 작업") == 1


@pytest.mark.ac("AC-AI-03-1")
def test_evidence_link_proposal_accept(
    api: TestClient, login: Login, factory: SessionFactory, app: Connection
) -> None:
    h = login(EMAIL[M_QA])
    sid = new_session(api, h)
    payload = link_payload(api, h)
    tc_id = payload["link_create"]["target_control_ids"][0]
    pid = make_proposal(factory, M_QA, "editor", sid, "evidence_link", payload)
    before = api.get("/api/v1/evidence/EV-0004/links", headers=h).json()["links"]
    assert tc_id not in {x["target_control_id"] for x in before}
    res = decide(api, h, pid)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "accepted" and res.json()["evidence_code"] == "EV-0004"
    after = api.get("/api/v1/evidence/EV-0004/links", headers=h).json()["links"]
    assert tc_id in {x["target_control_id"] for x in after}
    assert len(after) == len(before) + 1
    # 출처·감사: 연결 행의 source, 확인한 사용자가 actor 인 evidence.linked, 제안 accept 의 result_id
    set_org(app, DEMO)
    link = app.execute(
        text(
            "SELECT id::text, source, linked_by::text FROM evidence_link WHERE target_control_id = :t"
            " AND evidence_id = (SELECT id FROM evidence WHERE code = 'EV-0004')"
        ),
        {"t": tc_id},
    ).one()
    assert (link[1], link[2]) == ("copilot_proposal", M_QA)
    assert res.json()["result_id"] == link[0] and res.json()["result_type"] == "evidence_link"
    linked = [r for r in audit_rows(app, "evidence.linked") if r[2].get("proposal_id") == pid]
    assert len(linked) == 1
    assert (linked[0][0], linked[0][1]) == ("member", M_QA)
    assert linked[0][2]["source"] == "copilot_proposal"
    done = [r for r in audit_rows(app, "copilot.proposal.accept") if r[2]["proposal_id"] == pid]
    assert len(done) == 1 and done[0][1] == M_QA
    assert done[0][2]["result_id"] == link[0] and done[0][2]["kind"] == "evidence_link"


def test_evidence_link_already_linked_keeps_pending(
    api: TestClient, login: Login, factory: SessionFactory
) -> None:
    h = login(EMAIL[M_QA])
    sid = new_session(api, h)
    payload = link_payload(api, h)
    pid1 = make_proposal(factory, M_QA, "editor", sid, "evidence_link", payload)
    pid2 = make_proposal(factory, M_QA, "editor", sid, "evidence_link", payload)
    assert decide(api, h, pid1).status_code == 200
    res = decide(api, h, pid2)
    assert res.status_code == 409 and res.json()["code"] == "already_linked"
    assert api.get(f"/api/v1/copilot/proposals/{pid2}", headers=h).json()["status"] == "pending"
    assert decide(api, h, pid2, "reject").status_code == 200  # 정리할 수 있다


@pytest.mark.ac("AC-AI-03-2")
def test_reject_changes_no_business_data(
    api: TestClient, login: Login, factory: SessionFactory, app: Connection
) -> None:
    h = login(EMAIL[M_DEV])
    sid = new_session(api, h)
    pid = make_proposal(factory, M_DEV, "editor", sid, "task", task_payload(api, h))
    before = api.get("/api/v1/tasks", headers=h).json()["items"]
    res = decide(api, h, pid, "reject")
    assert res.status_code == 200 and res.json()["status"] == "rejected"
    assert res.json()["result_id"] is None and res.json()["decided_by"] == M_DEV
    assert api.get("/api/v1/tasks", headers=h).json()["items"] == before
    rows = [r for r in audit_rows(app, "copilot.proposal.reject") if r[2]["proposal_id"] == pid]
    assert len(rows) == 1 and rows[0][1] == M_DEV and rows[0][2]["source"] == "copilot_proposal"
    assert decide(api, h, pid, "accept").status_code == 409  # 거절된 제안은 확인할 수 없다
    assert task_titles(api, h) == [t["title"] for t in before]


@pytest.mark.ac("AC-ACC-01-5")
def test_viewer_cannot_decide(
    api: TestClient, login: Login, factory: SessionFactory, app: Connection
) -> None:
    ed = login(EMAIL[M_DEV])
    pid = make_proposal(
        factory, M_DEV, "editor", new_session(api, ed), "task", task_payload(api, ed)
    )
    viewer = login(EMAIL[M_VIEWER])
    assert decide(api, viewer, pid).status_code == 403
    assert api.get(f"/api/v1/copilot/proposals/{pid}", headers=viewer).status_code == 403
    # 방어: viewer 가 자기 세션에 제안을 갖고 있어도(만들 수는 없으므로 행을 직접 넣는다) 403
    set_org(app, DEMO)
    vs = new_session(api, viewer)
    app.execute(
        text(
            "INSERT INTO copilot_proposal (organization_id, session_id, kind, payload, reason) "
            "VALUES (:o, :s, 'task', CAST(:p AS jsonb), 'x')"
        ),
        {"o": str(DEMO), "s": vs, "p": '{"schema": "copilot_proposal.task/v1"}'},
    )
    own = app.execute(
        text("SELECT id::text FROM copilot_proposal WHERE session_id = :s"), {"s": vs}
    ).scalar()
    assert decide(api, viewer, own).status_code == 403
    assert api.get(f"/api/v1/copilot/proposals/{pid}", headers=ed).json()["status"] == "pending"
    assert "M9 시험 작업" not in task_titles(api, ed)


def test_other_editor_forbidden_admin_allowed_and_other_company_404(
    api: TestClient, login: Login, factory: SessionFactory
) -> None:
    owner = login(EMAIL[M_DEV])
    pid = make_proposal(
        factory, M_DEV, "editor", new_session(api, owner), "task", task_payload(api, owner)
    )
    qa = login(EMAIL[M_QA])
    assert decide(api, qa, pid).status_code == 403
    assert api.get(f"/api/v1/copilot/proposals/{pid}", headers=qa).status_code == 403
    assert "M9 시험 작업" not in task_titles(api, owner)
    other = login("admin@other.example")
    assert decide(api, other, pid).status_code == 404
    assert api.get(f"/api/v1/copilot/proposals/{pid}", headers=other).status_code == 404
    assert decide(api, owner, str(uuid.uuid4())).status_code == 404
    admin = login(EMAIL[M_ADMIN])
    res = decide(api, admin, pid)
    assert res.status_code == 200 and res.json()["decided_by"] == M_ADMIN
    task = next(
        t
        for t in api.get("/api/v1/tasks", headers=admin).json()["items"]
        if t["title"] == "M9 시험 작업"
    )
    assert task["created_by"] == M_ADMIN and task["source"] == "copilot_proposal"


def test_other_company_proposal_not_visible_to_demo(
    api: TestClient, login: Login, factory: SessionFactory
) -> None:
    oh = login("admin@other.example")
    sid = new_session(api, oh)
    pid = make_proposal(
        factory, M_OTHER_ADMIN, "admin", sid, "task",
        {"schema": "copilot_proposal.task/v1", "task_create": {}, "summary": {}}, org=OTHER,
    )  # fmt: skip
    demo = login(EMAIL[M_ADMIN])
    assert decide(api, demo, pid).status_code == 404
    assert api.get(f"/api/v1/copilot/sessions/{sid}/proposals", headers=demo).status_code == 404


@pytest.mark.ac("AC-AI-03-2")
def test_expired_proposal_is_not_applied(
    api: TestClient, login: Login, factory: SessionFactory, app: Connection
) -> None:
    h = login(EMAIL[M_DEV])
    sid = new_session(api, h)
    pid = make_proposal(factory, M_DEV, "editor", sid, "task", task_payload(api, h))
    set_org(app, DEMO)
    app.execute(
        text("UPDATE copilot_proposal SET expires_at = now() - interval '1 minute' WHERE id = :i"),
        {"i": pid},
    )
    assert api.get(f"/api/v1/copilot/proposals/{pid}", headers=h).json()["status"] == "expired"
    assert api.get(f"/api/v1/copilot/sessions/{sid}/proposals", headers=h).json()["items"] == []
    res = decide(api, h, pid)
    assert res.status_code == 410 and res.json()["code"] == "proposal_expired"
    assert res.json()["request_id"]
    stored = app.execute(
        text("SELECT status, result_id FROM copilot_proposal WHERE id = :i"), {"i": pid}
    ).one()
    assert tuple(stored) == ("expired", None)  # 오류 응답이어도 expired 기록은 커밋된다
    assert "M9 시험 작업" not in task_titles(api, h)
    assert decide(api, h, pid).status_code == 409


def test_expiry_ignores_server_today_override(
    make_client: Callable[..., TestClient], login: Login, factory: SessionFactory
) -> None:
    from datetime import date

    from tests.helpers import make_settings

    client = make_client(make_settings(copilot_today_override=date(2020, 1, 1)))
    res = client.post("/api/v1/auth/dev-login", json={"email": EMAIL[M_DEV]})
    h = {"Authorization": f"Bearer {res.json()['access_token']}"}
    pid = make_proposal(
        factory, M_DEV, "editor", new_session(client, h), "task", task_payload(client, h)
    )
    assert decide(client, h, pid).status_code == 200  # 기준일이 과거여도 만료는 실제 시각 기준


@pytest.mark.ac("AC-ACC-01-5")
def test_confirmer_without_permission_changes_nothing(
    api: TestClient, login: Login, factory: SessionFactory, app: Connection
) -> None:
    h = login(EMAIL[M_QA])
    pid = make_proposal(factory, M_QA, "editor", new_session(api, h), "task", task_payload(api, h))
    admin = login(EMAIL[M_ADMIN])
    set_org(app, DEMO)
    app.execute(
        text("UPDATE member SET org_role = 'viewer' WHERE id = :m"), {"m": M_QA}
    )  # 제안 뒤 강등
    assert decide(api, h, pid).status_code == 403
    assert "M9 시험 작업" not in task_titles(api, admin)
    set_org(app, DEMO)
    status = app.execute(
        text("SELECT status FROM copilot_proposal WHERE id = :i"), {"i": pid}
    ).scalar()
    assert status == "pending"


def test_invalid_payload_keeps_pending(
    api: TestClient, login: Login, factory: SessionFactory
) -> None:
    h = login(EMAIL[M_DEV])
    bad = {"schema": "copilot_proposal.task/v1", "task_create": {"title": "x"}, "summary": {}}
    pid = make_proposal(factory, M_DEV, "editor", new_session(api, h), "task", bad)
    res = decide(api, h, pid)
    assert res.status_code == 422 and res.json()["code"] == "invalid_proposal"
    assert api.get(f"/api/v1/copilot/proposals/{pid}", headers=h).json()["status"] == "pending"
    assert (
        api.post(
            f"/api/v1/copilot/proposals/{pid}/decision", headers=h, json={"decision": "maybe"}
        ).status_code
        == 422
    )
    assert (
        api.post(
            f"/api/v1/copilot/proposals/{pid}/decision",
            headers=h,
            json={"decision": "accept", "organization_id": str(OTHER)},
        ).status_code
        == 422
    )


# ---------- 피드백 ----------
def make_messages(
    factory: SessionFactory, member: str, answer_source: str = "model"
) -> dict[str, str]:
    with org_session(DEMO, factory) as s:
        cs = CopilotSession(organization_id=DEMO, member_id=uuid.UUID(member), view_context={})
        s.add(cs)
        s.flush()
        q = CopilotMessage(
            organization_id=DEMO, session_id=cs.id, role="user",
            content=f"{{{{member:{M_QA}}}}} 담당 작업은?", request_id="req-fb",
        )  # fmt: skip
        a = CopilotMessage(
            organization_id=DEMO, session_id=cs.id, role="assistant",
            content=f"{{{{member:{M_QA}}}}} 님 담당은 2건입니다.", request_id="req-fb",
            scenario="S2", tool_args={"answer": {"answer_source": answer_source}},
        )  # fmt: skip
        s.add_all([q, a])
        s.flush()
        return {"session": str(cs.id), "question": str(q.id), "answer": str(a.id)}


def feedback(api: TestClient, h: dict[str, str], mid: str, rating: str = "down", **kw: Any) -> Any:
    return api.post(
        f"/api/v1/copilot/messages/{mid}/feedback", headers=h, json={"rating": rating, **kw}
    )


@pytest.mark.ac("AC-AI-06-1")
def test_feedback_save_update_and_rules(
    api: TestClient, login: Login, factory: SessionFactory
) -> None:
    viewer = login(EMAIL[M_VIEWER])
    msgs = make_messages(factory, M_VIEWER)  # viewer 도 질문하므로 피드백을 남길 수 있다
    first = feedback(api, viewer, msgs["answer"], "down", reason="  수치가 달라요  ")
    assert first.status_code == 200, first.text
    assert (first.json()["rating"], first.json()["reason"], first.json()["updated"]) == (
        "down", "수치가 달라요", False,
    )  # fmt: skip
    second = feedback(api, viewer, msgs["answer"], "up")
    assert (
        second.json()["updated"] is True
        and second.json()["feedback_id"] == first.json()["feedback_id"]
    )
    assert second.json()["rating"] == "up" and second.json()["reason"] is None
    assert feedback(api, viewer, msgs["question"]).status_code == 422  # 질문 메시지
    assert feedback(api, viewer, msgs["answer"], reason="x" * 501).status_code == 422
    assert feedback(api, viewer, msgs["answer"], "meh").status_code == 422
    assert feedback(api, viewer, str(uuid.uuid4())).status_code == 404
    other = login(EMAIL[M_QA])  # 같은 회사 다른 사람의 세션 메시지
    assert feedback(api, other, msgs["answer"]).status_code == 404
    foreign = login("admin@other.example")
    assert feedback(api, foreign, msgs["answer"]).status_code == 404


@pytest.mark.ac("AC-AI-06-1")
def test_admin_review_list_scoped_and_ordered(
    api: TestClient, login: Login, factory: SessionFactory, app: Connection
) -> None:
    dev, viewer, admin = login(EMAIL[M_DEV]), login(EMAIL[M_VIEWER]), login(EMAIL[M_ADMIN])
    a = make_messages(factory, M_DEV, "model")
    b = make_messages(factory, M_VIEWER, "interrupted")
    feedback(api, dev, a["answer"], "up")
    feedback(api, viewer, b["answer"], "down", reason="끊겼어요")
    # 타사 피드백은 목록에 나오지 않는다
    oh = login("admin@other.example")
    with org_session(OTHER, factory) as s:
        cs = CopilotSession(
            organization_id=OTHER, member_id=uuid.UUID(M_OTHER_ADMIN), view_context={}
        )
        s.add(cs)
        s.flush()
        om = CopilotMessage(
            organization_id=OTHER, session_id=cs.id, role="assistant", content="타사 답변"
        )
        s.add(om)
        s.flush()
        other_msg = str(om.id)
    assert feedback(api, oh, other_msg, "down").status_code == 200

    res = api.get("/api/v1/copilot/feedback", headers=admin)
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["total"], body["up_count"], body["down_count"], body["days"]) == (2, 1, 1, 7)
    assert [i["rating"] for i in body["items"]] == ["down", "up"]  # 싫어요 우선
    first = body["items"][0]
    assert first["answer_source"] == "interrupted" and first["scenario"] == "S2"
    assert first["request_id"] == "req-fb" and first["reason"] == "끊겼어요"
    assert first["member_id"] == M_VIEWER and first["message_id"] == b["answer"]
    assert first["question"] == f"{{{{member:{M_QA}}}}} 담당 작업은?"  # 토큰은 그대로
    assert first["answer"].startswith(f"{{{{member:{M_QA}}}}}")
    assert "타사 답변" not in str(body)
    only_down = api.get("/api/v1/copilot/feedback?rating=down", headers=admin).json()
    assert only_down["total"] == 1
    # 기간 필터: 8일 전 피드백은 기본(7일)에서 빠지고 days=30 에서 보인다
    set_org(app, DEMO)
    app.execute(
        text(
            "UPDATE copilot_feedback SET created_at = now() - interval '8 days' WHERE message_id = :m"
        ),
        {"m": a["answer"]},
    )
    assert api.get("/api/v1/copilot/feedback", headers=admin).json()["total"] == 1
    assert api.get("/api/v1/copilot/feedback?days=30", headers=admin).json()["total"] == 2
    assert api.get("/api/v1/copilot/feedback?days=0", headers=admin).status_code == 422
    # 회사 admin 만(editor·viewer 403), 타사 admin 은 자기 회사 것만
    assert api.get("/api/v1/copilot/feedback", headers=dev).status_code == 403
    assert api.get("/api/v1/copilot/feedback", headers=viewer).status_code == 403
    mine = api.get("/api/v1/copilot/feedback", headers=oh).json()
    assert [i["message_id"] for i in mine["items"]] == [other_msg]


# ---------- 제안 형식·카드 일치 검증 ----------
def _decide_422(api: TestClient, h: dict[str, str], pid: str) -> None:
    res = decide(api, h, pid)
    assert res.status_code == 422 and res.json()["code"] == "invalid_proposal", res.text
    assert api.get(f"/api/v1/copilot/proposals/{pid}", headers=h).json()["status"] == "pending"


def test_link_proposal_rejects_non_id_forms_and_card_mismatch(
    api: TestClient, login: Login, factory: SessionFactory
) -> None:
    h = login(EMAIL[M_QA])
    sid = new_session(api, h)
    good = link_payload(api, h)
    # target·control_codes 형식은 v1 제안에 없다
    by_code = {**good, "link_create": {"target": "T-SDLA", "control_codes": ["SM-9"]}}
    mixed = {**good, "link_create": {**good["link_create"], "control_codes": ["SM-9"]}}
    # 카드에 보이는 코드와 실제 대상이 다르다
    wrong_ev = {**good, "summary": {**good["summary"], "evidence_code": "EV-0001"}}
    wrong_ctrl = {**good, "summary": {**good["summary"], "control_code": "NOPE-0"}}
    wrong_target = {**good, "summary": {**good["summary"], "target_code": "T-IS2000-SL2"}}
    for bad in (by_code, mixed, wrong_ev, wrong_ctrl, wrong_target):
        pid = make_proposal(factory, M_QA, "editor", sid, "evidence_link", bad)
        _decide_422(api, h, pid)
    ok = make_proposal(factory, M_QA, "editor", sid, "evidence_link", good)
    assert decide(api, h, ok).status_code == 200


def test_task_proposal_rejects_extra_fields_and_card_mismatch(
    api: TestClient, login: Login, factory: SessionFactory
) -> None:
    h = login(EMAIL[M_DEV])
    sid = new_session(api, h)
    good = task_payload(api, h)
    tc = good["task_create"]
    extra_assignee = {**good, "task_create": {**tc, "assignee_member_id": M_QA}}
    extra_milestone = {**good, "task_create": {**tc, "milestone": True}}
    wrong_title = {**good, "summary": {**good["summary"], "title": "다른 제목"}}
    wrong_ctrl = {**good, "summary": {**good["summary"], "control_code": "NOPE-0"}}
    wrong_target = {**good, "summary": {**good["summary"], "target_code": "T-IS2000-SL2"}}
    wrong_due = {**good, "summary": {**good["summary"], "due_date": "2030-01-01"}}
    for bad in (extra_assignee, extra_milestone, wrong_title, wrong_ctrl, wrong_target, wrong_due):
        pid = make_proposal(factory, M_DEV, "editor", sid, "task", bad)
        _decide_422(api, h, pid)
    assert "M9 시험 작업" not in task_titles(api, h)
    ok = make_proposal(factory, M_DEV, "editor", sid, "task", good)
    assert decide(api, h, ok).status_code == 200


# ---------- 동시 확인 ----------
class _Clone:
    """커밋이 필요한 동시성 테스트용 템플릿 복제 DB. 끝나면 지운다."""

    def __init__(self, test_db: str, owner: Any, app_engine: Any) -> None:
        self.name = f"{test_db}_m9"
        owner.dispose()
        app_engine.dispose()
        _recreate_db(self.name, template=test_db)
        self.engine = make_engine("app_user", self.name)
        self.fac = sessionmaker(self.engine, expire_on_commit=False)
        self.who = principal(M_DEV, "editor")

    def new_proposal(self, title: str) -> uuid.UUID:
        with org_session(DEMO, self.fac) as s:
            cs = CopilotSession(organization_id=DEMO, member_id=uuid.UUID(M_DEV), view_context={})
            s.add(cs)
            s.flush()
            row = s.execute(
                text(
                    "SELECT t.id::text, tc.id::text, c.code FROM certification_target t "
                    "JOIN target_control tc ON tc.target_id = t.id "
                    "JOIN control c ON c.id = tc.control_id WHERE t.code = 'T-SDLA' LIMIT 1"
                )
            ).one()
            payload = {
                "schema": "copilot_proposal.task/v1",
                "request_id": "req-conc",
                "task_create": {"target": row[0], "target_control_id": row[1], "title": title},
                "summary": {"target_code": "T-SDLA", "control_code": row[2], "title": title},
            }
            made = proposal_service.create_proposal(
                s, self.who, copilot_session_id=cs.id, kind="task", payload=payload, reason="r"
            )
        return uuid.UUID(made["proposal_id"])

    def count(self, sql: str, **params: Any) -> int:
        with org_session(DEMO, self.fac) as s:
            return s.execute(text(sql), params).scalar() or 0

    def close(self) -> None:
        self.engine.dispose()
        admin = make_engine("migrator", "postgres").execution_options(isolation_level="AUTOCOMMIT")
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{self.name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def clone(test_db: str, owner_engine: Any, app_engine: Any) -> Iterator[_Clone]:  # noqa: F811
    c = _Clone(test_db, owner_engine, app_engine)
    try:
        yield c
    finally:
        c.close()


def _run_decisions(clone: _Clone, pid: uuid.UUID, decisions: list[str]) -> list[str]:
    barrier = threading.Barrier(len(decisions))
    outcomes: list[str] = []

    def run(decision: str) -> None:
        barrier.wait()
        try:
            with org_session(DEMO, clone.fac) as s:
                proposal_service.decide_proposal(s, clone.who, pid, decision)
            outcomes.append("ok")
        except ApiError as exc:
            outcomes.append(str(exc.status_code))
        except Exception as exc:  # 연결 끊김 같은 환경 오류가 단언에 드러나게 한다
            outcomes.append(f"{type(exc).__name__}: {exc}"[:200])

    threads = [threading.Thread(target=run, args=(d,)) for d in decisions]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return outcomes


@pytest.mark.ac("AC-AI-03-2")
def test_concurrent_accepts_apply_once(clone: _Clone) -> None:
    pid = clone.new_proposal("동시성 작업")
    assert sorted(_run_decisions(clone, pid, ["accept", "accept"])) == ["409", "ok"]
    assert clone.count("SELECT count(*) FROM task WHERE title = '동시성 작업'") == 1
    audits = "SELECT count(*) FROM audit_event WHERE payload->>'proposal_id' = :p"
    assert clone.count(audits, p=str(pid)) == 2  # task.create + copilot.proposal.accept


@pytest.mark.ac("AC-AI-03-2")
def test_concurrent_accept_and_reject_only_one_wins(clone: _Clone) -> None:
    pid = clone.new_proposal("경합 작업")
    assert sorted(_run_decisions(clone, pid, ["accept", "reject"])) == ["409", "ok"]
    accepted = clone.count(
        "SELECT count(*) FROM copilot_proposal WHERE id = :p AND status = 'accepted'", p=str(pid)
    )
    tasks = clone.count("SELECT count(*) FROM task WHERE title = '경합 작업'")
    assert tasks == accepted  # 확인이 이겼으면 작업 1건, 거절이 이겼으면 0건


@pytest.mark.ac("AC-AI-03-2")
def test_decision_waits_for_row_lock(clone: _Clone) -> None:
    """한 연결이 제안 행을 FOR UPDATE 로 잡고 있으면 accept 는 기다리고, 풀린 뒤 새 상태를 본다.

    행 잠금(with_for_update)을 지우면 accept 가 바로 끝나 첫 단언에서 실패한다.
    """
    pid = clone.new_proposal("잠금 작업")
    holder = clone.engine.connect()
    done = threading.Event()
    outcome: list[str] = []

    def run() -> None:
        try:
            with org_session(DEMO, clone.fac) as s:
                proposal_service.decide_proposal(s, clone.who, pid, "accept")
            outcome.append("ok")
        except ApiError as exc:
            outcome.append(str(exc.status_code))
        finally:
            done.set()

    try:
        with holder.begin():
            holder.execute(text("SELECT set_config('app.current_org', :o, true)"), {"o": str(DEMO)})
            holder.execute(
                text("SELECT 1 FROM copilot_proposal WHERE id = :p FOR UPDATE"), {"p": str(pid)}
            )
            t = threading.Thread(target=run)
            t.start()
            assert not done.wait(1.5), "accept 가 행 잠금을 기다리지 않았다"
            holder.execute(
                text("UPDATE copilot_proposal SET status = 'rejected' WHERE id = :p"),
                {"p": str(pid)},
            )
        t.join(10)
    finally:
        holder.close()
    assert outcome == ["409"]  # 잠금이 풀린 뒤 갱신된 상태(rejected)를 보고 거절한다
    assert clone.count("SELECT count(*) FROM task WHERE title = '잠금 작업'") == 0
