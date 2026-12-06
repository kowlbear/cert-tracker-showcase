"""증적 업로드·연결·검토·격리·권한 (AC-EVD-01~02, AC-ACC-01-4·5). 실제 PostgreSQL, 저장소는 메모리 구현."""

import hashlib
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from app.adapters.storage import MemoryStorage, StorageError
from app.db.session import org_session
from app.errors import ApiError
from app.schemas.evidence import EvidenceMeta
from app.services import evidence_service
from app.services.authz import Principal
from tests.db.conftest import DEMO, M_ADMIN, M_DEV, OTHER, set_org
from tests.helpers import make_settings

Login = Callable[[str], dict[str, str]]
PDF = b"%PDF-1.4 test report body for password policy check\n"
TITLE = "IS-2000 비밀번호 정책 검증 보고서"


def _upload(
    api: TestClient, h: dict[str, str], data: bytes = PDF, title: str = TITLE, **extra: Any
) -> Any:
    form = {"title": title, "type": "test_report", **extra}
    return api.post(
        "/api/v1/evidence",
        headers=h,
        data=form,
        files={"file": ("report.pdf", data, "application/pdf")},
    )


def _storage(api: TestClient) -> MemoryStorage:
    storage = api.app.state.storage  # type: ignore[attr-defined]
    assert isinstance(storage, MemoryStorage)
    return storage


def _progress(api: TestClient, h: dict[str, str], target: str) -> tuple[Any, Any]:
    p = api.get(f"/api/v1/targets/{target}/progress", headers=h).json()
    return p["progress_pct"], p["gap_count"]


def _other_ids(owner: Connection) -> dict[str, str]:
    set_org(owner, OTHER)  # app_user + RLS: 다른 회사 컨텍스트로 읽는다
    ev = owner.execute(
        text("select id from evidence where organization_id = :o"), {"o": str(OTHER)}
    ).scalar_one()
    ver = owner.execute(
        text("select id from evidence_version where evidence_id = :e"), {"e": str(ev)}
    ).scalar()
    if ver is None:  # 타사 증적에 버전이 없으면 하나 만든다(테스트 트랜잭션에서 롤백)
        ver = owner.execute(
            text(
                "insert into evidence_version (organization_id, evidence_id, version, blob_path, sha256, uploaded_by) "
                "values (:o, :e, 1, :p, :h, '00000000-0000-0000-0000-0000000b0001') returning id"
            ),
            {"o": str(OTHER), "e": str(ev), "p": f"{OTHER}/evidence/x/v1", "h": "0" * 64},
        ).scalar_one()
    tc = owner.execute(
        text("select id from target_control where organization_id = :o limit 1"), {"o": str(OTHER)}
    ).scalar()
    return {"evidence": str(ev), "version": str(ver) if ver else "", "tc": str(tc) if tc else ""}


@pytest.mark.ac("AC-EVD-01-1")
@pytest.mark.ac("AC-EVD-01-2")
@pytest.mark.ac("AC-EVD-02-1")
@pytest.mark.ac("AC-EVD-02-2")
def test_acceptance_flow_upload_link_submit_approve_audit(api: TestClient, login: Login) -> None:
    editor, admin = login("dev@demo.example"), login("security@demo.example")
    before = _progress(api, admin, "T-IS2000-SL2")
    assert before == (20.8, 42)

    res = _upload(api, editor)
    assert res.status_code == 201, res.text
    ev = res.json()
    code, version = ev["evidence_code"], ev["versions"][0]
    assert code.startswith("EV-") and ev["current_version"] == 1
    assert ev["approval_status"] == "draft" and version["version"] == 1
    assert version["sha256"] == hashlib.sha256(PDF).hexdigest()
    assert version["uploaded_by"] == M_DEV
    # 저장 경로는 서버가 만든 회사별 접두어. 클라이언트 파일 이름은 쓰지 않는다
    paths = list(_storage(api).blobs)
    assert len(paths) == 1 and paths[0].startswith(f"{DEMO}/evidence/{ev['evidence_id']}/")
    assert "report" not in paths[0]

    # 3개 요구사항에 연결(업무 코드로)
    codes = ["CR 1.7", "CR 1.5", "CR 1.11"]
    res = api.post(
        f"/api/v1/evidence/{code}/links",
        headers=editor,
        json={"target": "T-IS2000-SL2", "control_codes": codes},
    )
    assert res.status_code == 201, res.text
    links = res.json()["links"]
    assert sorted(lk["control_code"] for lk in links) == sorted(codes)
    assert {lk["target_code"] for lk in links} == {"T-IS2000-SL2"}
    again = api.post(
        f"/api/v1/evidence/{code}/links",
        headers=editor,
        json={"target": "T-IS2000-SL2", "control_codes": codes},
    )
    assert len(again.json()["links"]) == 3  # 멱등: 중복 없음
    # 반대편: 요구사항에서 증적이 보인다
    tc_id = links[0]["target_control_id"]
    side = api.get(f"/api/v1/target-controls/{tc_id}/evidence", headers=editor).json()
    assert [lk["evidence_code"] for lk in side["links"]] == [code]
    assert api.get(f"/api/v1/evidence/{code}", headers=editor).json()["link_count"] == 3

    # 제출 -> 본인 승인 409(DB 트리거) -> 다른 사람 승인
    vid = version["version_id"]
    review = f"/api/v1/evidence-versions/{vid}/review"
    sub = api.post(review, headers=editor, json={"action": "submit", "comment": "검토 요청"})
    assert sub.status_code == 200 and sub.json()["approval_status"] == "pending"
    own = api.post(review, headers=editor, json={"action": "approve"})
    assert own.status_code == 409 and own.json()["code"] == "self_approval_forbidden"
    assert own.json()["request_id"]
    assert (
        api.get(f"/api/v1/evidence/{code}", headers=editor).json()["approval_status"] == "pending"
    )
    ok = api.post(review, headers=admin, json={"action": "approve", "comment": "확인했습니다"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["approval_status"] == "approved" and ok.json()["comment"] == "확인했습니다"
    detail = api.get(f"/api/v1/evidence/{code}", headers=editor).json()
    assert detail["approval_status"] == "approved" and detail["approved_at"]

    # 감사 로그: 제출 -> 승인 순서, 체인 검증 통과
    trail = api.get(f"/api/v1/audit?object_id={code}&object_type=evidence", headers=admin).json()
    actions = [e["action"] for e in trail["items"]]
    assert actions == ["evidence.created"] + ["evidence.linked"] * 3 + [
        "evidence.submitted",
        "evidence.approved",
    ]
    assert trail["items"][-1]["actor_member_id"] == M_ADMIN
    assert trail["items"][-1]["object_code"] == code
    verify = api.get("/api/v1/audit/verify", headers=admin).json()
    assert verify["valid"] is True and verify["bad"] == 0 and verify["unlinked"] == 0
    print("VERIFY", verify)

    # 진척: 뷰는 target_control.status만 센다. 증적 승인만으로는 달라지지 않고,
    # 요구사항의 승인된 증적 수(뷰 기반 카운트)만 갱신된다
    assert _progress(api, admin, "T-IS2000-SL2") == before
    items = api.get("/api/v1/targets/T-IS2000-SL2/controls?limit=500", headers=admin).json()
    cr17 = next(i for i in items["items"] if i["control_code"] == "CR 1.7")
    assert cr17["linked_evidence_count"] == 1 and cr17["approved_evidence_count"] == 1
    print("PROGRESS", before, _progress(api, admin, "T-IS2000-SL2"))


@pytest.mark.ac("AC-EVD-02-2")
def test_reject_and_resubmit(api: TestClient, login: Login) -> None:
    editor, admin = login("dev@demo.example"), login("security@demo.example")
    ev = _upload(api, editor).json()
    vid = ev["versions"][0]["version_id"]
    url = f"/api/v1/evidence-versions/{vid}/review"
    assert api.post(url, headers=admin, json={"action": "approve"}).status_code == 409  # draft
    api.post(url, headers=editor, json={"action": "submit"})
    assert api.post(url, headers=admin, json={"action": "reject"}).status_code == 422  # 사유 필수
    rej = api.post(url, headers=admin, json={"action": "reject", "comment": "범위 부족"})
    assert rej.json()["approval_status"] == "rejected"
    assert api.post(url, headers=editor, json={"action": "submit"}).json()["approval_status"] == (
        "pending"
    )


@pytest.mark.ac("AC-EVD-02-3")
def test_approved_version_changes_only_by_new_version(
    api: TestClient, login: Login, factory: sessionmaker
) -> None:
    editor, admin = login("dev@demo.example"), login("security@demo.example")
    ev = _upload(api, editor).json()
    v1 = ev["versions"][0]
    url = f"/api/v1/evidence-versions/{v1['version_id']}/review"
    api.post(url, headers=editor, json={"action": "submit"})
    assert api.post(url, headers=admin, json={"action": "approve"}).status_code == 200

    # 승인된 버전의 파일·해시를 바꾸는 API 경로는 없다
    for method in ("put", "patch", "delete"):
        res = getattr(api, method)(f"/api/v1/evidence-versions/{v1['version_id']}", headers=editor)
        assert res.status_code in (404, 405)
    # DB 트리거 거부는 409로 바뀐다
    with org_session(DEMO, factory) as session:
        with pytest.raises(DBAPIError) as raised, session.begin_nested():
            session.execute(
                text("update evidence_version set sha256 = :h where id = :i"),
                {"h": "0" * 64, "i": v1["version_id"]},
            )
        mapped = evidence_service.translate_db_error(raised.value)
        assert mapped is not None and mapped.status_code == 409
        assert mapped.code == "approved_immutable"

    # 새 버전: 새 행·새 Blob, v1은 그대로
    new = api.post(
        f"/api/v1/evidence/{ev['evidence_code']}/versions",
        headers=editor,
        files={"file": ("v2.pdf", b"second revision", "application/pdf")},
    )
    assert new.status_code == 201, new.text
    body = new.json()
    assert body["current_version"] == 2 and body["approval_status"] == "draft"
    by_no = {v["version"]: v for v in body["versions"]}
    assert by_no[1]["approval_status"] == "approved" and by_no[1]["sha256"] == v1["sha256"]
    assert by_no[2]["sha256"] == hashlib.sha256(b"second revision").hexdigest()
    storage = _storage(api)
    assert len(storage.blobs) == 2
    first = api.get(f"/api/v1/evidence-versions/{v1['version_id']}/file", headers=editor)
    assert first.content == PDF  # v1 파일은 그대로 내려받힌다
    # 오래된 버전은 더 검토할 수 없다
    old = api.post(url, headers=admin, json={"action": "reject", "comment": "x"})
    assert old.status_code == 409


@pytest.mark.ac("AC-ACC-01-4")
def test_other_company_ids_are_404(
    api: TestClient,
    login: Login,
    app: Connection,
    factory: sessionmaker,
) -> None:
    ids = _other_ids(app)
    admin = login("security@demo.example")
    assert api.get(f"/api/v1/evidence/{ids['evidence']}", headers=admin).status_code == 404
    assert api.get(f"/api/v1/evidence/{ids['evidence']}/links", headers=admin).status_code == 404
    mine = _upload(api, admin).json()
    # 같은 코드(EV-0001)는 자기 회사 것으로 해석된다(타사 제목이 새지 않는다)
    own = api.get("/api/v1/evidence/EV-0001", headers=admin).json()
    assert own["title"] != "타사 기밀 설계서"
    if ids["version"]:
        assert (
            api.get(f"/api/v1/evidence-versions/{ids['version']}/file", headers=admin).status_code
            == 404
        )
        review = f"/api/v1/evidence-versions/{ids['version']}/review"
        assert api.post(review, headers=admin, json={"action": "submit"}).status_code == 404
    assert (
        api.post(
            f"/api/v1/evidence/{ids['evidence']}/links",
            headers=admin,
            json={"target_control_ids": [ids["tc"]]},
        ).status_code
        == 404
    )
    assert ids["tc"]
    res = api.post(
        f"/api/v1/evidence/{mine['evidence_code']}/links",
        headers=admin,
        json={"target_control_ids": [ids["tc"]]},
    )
    assert res.status_code == 404
    assert (
        api.post(
            f"/api/v1/evidence/{ids['evidence']}/versions",
            headers=admin,
            files={"file": ("a.pdf", b"x", "application/pdf")},
        ).status_code
        == 404
    )
    assert (
        api.get(f"/api/v1/target-controls/{ids['tc']}/evidence", headers=admin).status_code == 404
    )


@pytest.mark.ac("AC-ACC-01-5")
def test_viewer_cannot_write_and_nothing_changes(api: TestClient, login: Login) -> None:
    editor, viewer = login("dev@demo.example"), login("viewer@demo.example")
    ev = _upload(api, editor).json()
    vid = ev["versions"][0]["version_id"]
    count = len(api.get("/api/v1/evidence?limit=200", headers=viewer).json()["items"])
    blobs = len(_storage(api).blobs)
    assert _upload(api, viewer, title="막힘").status_code == 403
    files = {"file": ("a.pdf", b"x", "application/pdf")}
    assert (
        api.post(
            f"/api/v1/evidence/{ev['evidence_code']}/versions", headers=viewer, files=files
        ).status_code
        == 403
    )
    link = {"target": "T-IS2000-SL2", "control_codes": ["CR 1.7"]}
    assert (
        api.post(f"/api/v1/evidence/{ev['evidence_code']}/links", headers=viewer, json=link)
    ).status_code == 403
    assert (
        api.post(
            f"/api/v1/evidence-versions/{vid}/review", headers=viewer, json={"action": "submit"}
        ).status_code
        == 403
    )
    assert len(api.get("/api/v1/evidence?limit=200", headers=viewer).json()["items"]) == count
    assert len(_storage(api).blobs) == blobs
    assert api.get(f"/api/v1/evidence/{ev['evidence_code']}", headers=viewer).status_code == 200
    assert api.get("/api/v1/audit", headers=viewer).status_code == 403
    # 서비스 계층도 따로 막는다
    with pytest.raises(ApiError) as err:
        evidence_service.create_evidence(
            None,  # type: ignore[arg-type]
            Principal("member", M_ADMIN, DEMO, "viewer"),
            MemoryStorage(),
            EvidenceMeta(title="t", type="record"),
            filename="a",
            content_type=None,
            data=b"x",
            max_bytes=10,
        )
    assert err.value.status_code == 403


def test_upload_validation_and_failure_modes(make_client: Callable[..., TestClient]) -> None:
    api = make_client(make_settings(max_upload_bytes=16))
    h = {
        "Authorization": "Bearer "
        + api.post("/api/v1/auth/dev-login", json={"email": "dev@demo.example"}).json()[
            "access_token"
        ]
    }
    assert _upload(api, h, data=b"").status_code == 422
    assert _upload(api, h, data=b"x" * 17).status_code == 413
    assert _upload(api, h, data=b"x" * 16).status_code == 201
    bad = api.post(
        "/api/v1/evidence",
        headers=h,
        data={"title": "t", "type": "Bad Type!"},
        files={"file": ("a.pdf", b"x", "application/pdf")},
    )
    assert bad.status_code == 422
    # 경로 조작 문자가 든 파일 이름: 저장 경로에는 쓰이지 않고, 감사에는 마지막 조각만 남는다
    res = api.post(
        "/api/v1/evidence",
        headers=h,
        data={"title": "경로 시험", "type": "record"},
        files={"file": ("../../etc/passwd.pdf", b"x", "application/pdf")},
    )
    assert res.status_code == 201
    assert all(".." not in p and "passwd" not in p for p in _storage(api).blobs)

    # Blob 쓰기가 실패하면 DB도 남지 않는다(503, 롤백)
    class Broken(MemoryStorage):
        def put(self, path: str, data: bytes, content_type: str) -> None:
            raise StorageError("down")

    before = api.get("/api/v1/evidence?limit=200", headers=h).json()["items"]
    api.app.state.storage = Broken()  # type: ignore[attr-defined]
    assert _upload(api, h, data=b"small", title="실패해야 함").status_code == 503
    after = api.get("/api/v1/evidence?limit=200", headers=h).json()["items"]
    assert [i["evidence_code"] for i in after] == [i["evidence_code"] for i in before]


def test_download_checks_stored_hash(api: TestClient, login: Login) -> None:
    editor = login("dev@demo.example")
    ev = _upload(api, editor).json()
    vid = ev["versions"][0]["version_id"]
    res = api.get(f"/api/v1/evidence-versions/{vid}/file", headers=editor)
    assert res.status_code == 200 and res.content == PDF
    assert res.headers["x-content-sha256"] == hashlib.sha256(PDF).hexdigest()
    assert res.headers["content-type"] == "application/pdf"
    storage = _storage(api)
    path = next(iter(storage.blobs))
    storage.blobs[path] = type(storage.blobs[path])(b"tampered", "application/pdf")
    bad = api.get(f"/api/v1/evidence-versions/{vid}/file", headers=editor)
    assert bad.status_code == 500 and bad.json()["code"] == "integrity_mismatch"
    # 시드 버전은 Blob이 없다 -> 404
    seed = api.get("/api/v1/evidence/EV-0001", headers=editor).json()["versions"][0]
    miss = api.get(f"/api/v1/evidence-versions/{seed['version_id']}/file", headers=editor)
    assert miss.status_code == 404


def test_list_search_and_codes(api: TestClient, login: Login) -> None:
    h = login("viewer@demo.example")
    allitems = api.get("/api/v1/evidence?limit=200", headers=h).json()["items"]
    assert len(allitems) >= 10
    assert {"evidence_code", "evidence_id", "link_count", "approval_status"} <= set(allitems[0])
    hit = api.get("/api/v1/evidence?q=퍼징", headers=h).json()["items"]
    assert [i["evidence_code"] for i in hit] == ["EV-0004"]
    pending = api.get("/api/v1/evidence?status=pending", headers=h).json()["items"]
    assert "EV-0004" in {i["evidence_code"] for i in pending}
    assert all(i["approval_status"] == "pending" for i in pending)
    on_target = api.get("/api/v1/evidence?target=T-IS2000-SL2", headers=h).json()["items"]
    assert "EV-0006" in {i["evidence_code"] for i in on_target}
    by_control = api.get("/api/v1/evidence?control_code=CR 1.1", headers=h).json()["items"]
    assert [i["evidence_code"] for i in by_control] == ["EV-0006"]
    assert api.get("/api/v1/evidence?q=%25", headers=h).json()["items"] == []  # % 는 문자 그대로
    by_code = api.get("/api/v1/evidence/EV-0008", headers=h).json()
    by_id = api.get(f"/api/v1/evidence/{by_code['evidence_id']}", headers=h).json()
    assert by_code == by_id and by_code["evidence_code"] == "EV-0008"
    links = api.get("/api/v1/evidence/EV-0008/links", headers=h).json()
    assert links["links"][0]["target_code"] == "T-SDLA" and links["links"][0]["control_code"]
    assert api.get("/api/v1/evidence/EV-9999", headers=h).status_code == 404


def test_unlink_and_outbox(api: TestClient, login: Login, app: Connection) -> None:
    editor, admin = login("dev@demo.example"), login("security@demo.example")
    ev = _upload(api, editor).json()
    code = ev["evidence_code"]
    body = {"target": "T-IS2000-SL2", "control_codes": ["CR 1.7", "CR 1.5"]}
    links = api.post(f"/api/v1/evidence/{code}/links", headers=editor, json=body).json()["links"]
    tc = next(lk["target_control_id"] for lk in links if lk["control_code"] == "CR 1.5")
    res = api.delete(f"/api/v1/evidence/{code}/links?target_control_id={tc}", headers=editor)
    assert res.status_code == 200 and [lk["control_code"] for lk in res.json()["links"]] == [
        "CR 1.7"
    ]
    assert (
        api.delete(
            f"/api/v1/evidence/{code}/links?target_control_id={tc}", headers=editor
        ).status_code
        == 404
    )
    assert api.delete(f"/api/v1/evidence/{code}/links", headers=editor).status_code == 422
    actions = [
        e["action"]
        for e in api.get(f"/api/v1/audit?object_id={code}", headers=admin).json()["items"]
    ]
    assert actions == [
        "evidence.created",
        "evidence.linked",
        "evidence.linked",
        "evidence.unlinked",
    ]
    # outbox: 감사와 같은 트랜잭션에 같은 수만큼
    set_org(app, DEMO)
    types = [
        r[0]
        for r in app.execute(
            text(
                "select type from outbox_event where payload->>'evidence_code' = :c order by created_at, id"
            ),
            {"c": code},
        )
    ]
    assert sorted(types) == sorted(actions)
