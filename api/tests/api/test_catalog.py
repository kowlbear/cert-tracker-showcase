"""카탈로그·기준선 (AC-CAT-01-1~2, AC-CAT-02-1~2)."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from tests.db.conftest import OTHER, set_org

Login = Callable[[str], dict[str, str]]
CSV_OK = (
    "code,group_code,group_name_ko,title_en,title_ko,level_type,component_scope,sort_order,"
    "summary_ko,evidence_guide_ko\n"
    "TX-1,TX,시험 그룹,Test item one,시험 항목 1,SL,all,1,자체 요약 한 줄,시험 증적\n"
    "TX-2,TX,시험 그룹,Test item two,시험 항목 2,SL,all,2,자체 요약 두 줄,\n"
)


def _import(api: TestClient, headers: dict[str, str], csv: str, version: str = "t1"):
    return api.post(
        "/api/v1/catalog/import",
        headers=headers,
        data={"source": "TEST-SRC", "version": version},
        files={"file": ("catalog.csv", csv.encode(), "text/csv")},
    )


@pytest.mark.ac("AC-CAT-01-1")
def test_catalog_lists_summaries_only(api: TestClient, login: Login) -> None:
    h = login("viewer@demo.example")
    res = api.get("/api/v1/catalog/IEC62443-4-2/controls", headers=h)
    assert res.status_code == 200
    items = res.json()["items"]
    keys = {"control_code", "catalog", "group_code", "title_ko", "level_type"}
    assert items and keys <= set(items[0])
    assert any(i["control_code"] == "CR 1.7" for i in items)
    res = api.get("/api/v1/catalog/IEC62443-4-1/controls?group=SVV", headers=h)
    assert {i["group_code"] for i in res.json()["items"]} == {"SVV"}
    detail = api.get("/api/v1/controls/SVV-3", headers=h).json()
    assert detail["control_code"] == "SVV-3" and detail["catalog"] == "IEC62443-4-1"
    assert detail["summary_ko"] and detail["evidence_guide_ko"]
    assert {s["target_code"] for s in detail["company_status"]} == {"T-SDLA"}
    assert detail["company_status"][0]["status"] == "in_progress"
    assert any(r["control_code"] == "CR 3.5" for r in detail["related_controls"])


@pytest.mark.ac("AC-CAT-01-2")
def test_catalog_import_is_operator_only(
    api: TestClient, login: Login, login_platform: Login, app: Connection
) -> None:
    for h in (login("security@demo.example"), login("viewer@demo.example")):
        assert _import(api, h, CSV_OK).status_code == 403
    assert _import(api, login_platform("developer@platform.example"), CSV_OK).status_code == 403
    assert _import(api, {}, CSV_OK).status_code == 401
    op = login_platform("operator@platform.example")
    res = _import(api, op, CSV_OK)
    assert res.status_code == 200, res.text
    assert res.json()["created"] == 2
    again = _import(api, op, CSV_OK)
    assert again.json()["created"] == 0 and again.json()["updated"] == 2
    set_org(app, OTHER)
    n = app.execute(
        text(
            "SELECT count(*) FROM control c JOIN control_catalog cc ON cc.id=c.catalog_id "
            "WHERE cc.source='TEST-SRC'"
        )
    ).scalar()
    assert n == 2


def test_catalog_import_rejects_standard_text_columns(
    api: TestClient, login_platform: Login, app: Connection
) -> None:
    h = login_platform("operator@platform.example")
    bad = CSV_OK.replace("summary_ko,evidence_guide_ko\n", "summary_ko,requirement_text\n", 1)
    res = _import(api, h, bad)
    assert res.status_code == 400 and res.json()["code"] == "unknown_column"
    assert "requirement_text" in res.json()["message"]
    bad_row = CSV_OK.replace(",SL,all,1,", ",XX,all,1,", 1)
    res = _import(api, h, bad_row)
    assert res.status_code == 422 and "행 2" in res.json()["message"]
    n = app.execute(text("SELECT count(*) FROM control_catalog WHERE source='TEST-SRC'")).scalar()
    assert n == 0


@pytest.mark.ac("AC-CAT-02-1")
def test_publish_baseline_visible_to_all_orgs_and_keeps_old(
    api: TestClient, login: Login, login_platform: Login
) -> None:
    viewer = login("viewer@demo.example")
    before = api.get("/api/v1/profiles", headers=viewer).json()["items"]
    old = next(p for p in before if p["standard"] == "IEC62443-4-2")
    old_detail = api.get(f"/api/v1/profiles/{old['id']}", headers=viewer).json()
    body = {
        "name": old["name"],
        "kind": "cert_baseline",
        "standard": "IEC62443-4-2",
        "target_level": 2,
        "version": "v2-test",
        "source_profile_id": old["id"],
    }
    admin = login("security@demo.example")
    assert api.post("/api/v1/profiles", headers=admin, json=body).status_code == 403
    dev = login_platform("developer@platform.example")
    assert api.post("/api/v1/profiles", headers=dev, json=body).status_code == 403
    op = login_platform("operator@platform.example")
    res = api.post("/api/v1/profiles", headers=op, json=body)
    assert res.status_code == 201, res.text
    new_id = res.json()["id"]
    assert res.json()["control_count"] == old_detail["control_count"]
    assert api.post("/api/v1/profiles", headers=op, json=body).status_code == 409

    other = login("admin@other.example")
    versions = {p["version"] for p in api.get("/api/v1/profiles", headers=other).json()["items"]}
    assert {"v1-draft", "v2-test"} <= versions
    assert api.get(f"/api/v1/profiles/{new_id}", headers=other).status_code == 200
    assert api.get(f"/api/v1/profiles/{old['id']}", headers=other).json() == old_detail


@pytest.mark.ac("AC-CAT-02-2")
def test_locked_items_cannot_be_modified_or_deleted(api: TestClient, login: Login) -> None:
    admin = login("security@demo.example")
    tcs = api.get("/api/v1/targets/T-IS2000-SL2/controls?group=FR1", headers=admin).json()["items"]
    tc = tcs[0]["target_control_id"]
    # 회사가 기준선 항목을 지우는 API는 없다(제외는 사유·승인 경로로만)
    res = api.delete(f"/api/v1/target-controls/{tc}", headers=admin)
    assert res.status_code == 405 and res.json()["code"] == "method_not_allowed"
    for body in ({"applicable": False}, {"locked": False}, {"control_id": tc}):
        res = api.patch(f"/api/v1/target-controls/{tc}", headers=admin, json=body)
        assert res.status_code == 422, body
    item = api.get(f"/api/v1/target-controls/{tc}", headers=admin).json()
    assert item["applicable"] is True
    assert api.get("/api/v1/targets/T-IS2000-SL2/progress", headers=admin).json()["total"] == 53
