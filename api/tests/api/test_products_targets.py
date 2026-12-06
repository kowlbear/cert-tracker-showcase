"""제품·인증 목표·인수 시나리오 (AC-TRK-01~02, AC-ACC-01-4·5)."""

from collections.abc import Callable
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from tests.db.conftest import DEMO, set_org

Login = Callable[[str], dict[str, str]]
PRODUCT_CSV = (
    "code,name,type,component_type,cra_class,notes\n"
    "IS-4000,IS-4000 스위치,digital_product,NDR,,시험 제품\n"
    "PK-1,포장 라인,packaging,,,\n"
    "BAD-1,잘못된 제품,gadget,,,\n"
    ",이름만 있음,process,,,\n"
    "IS-2000,중복 코드,digital_product,NDR,,\n"
)
NEW_PRODUCT = {
    "code": "IS-3000",
    "name": "IS-3000",
    "type": "digital_product",
    "component_type": "NDR",
}


def _baseline_id(api: TestClient, h: dict[str, str], standard: str) -> str:
    items = api.get("/api/v1/profiles", headers=h).json()["items"]
    return next(p["id"] for p in items if p["standard"] == standard)


@pytest.mark.ac("AC-TRK-01-1")
def test_admin_registers_product_in_own_org(api: TestClient, login: Login, app: Connection) -> None:
    admin = login("security@demo.example")
    res = api.post("/api/v1/products", headers=admin, json=NEW_PRODUCT)
    assert res.status_code == 201 and res.json()["product_code"] == "IS-3000"
    set_org(app, DEMO)
    assert app.execute(text("SELECT count(*) FROM product WHERE code='IS-3000'")).scalar() == 1
    dup = api.post("/api/v1/products", headers=admin, json={**NEW_PRODUCT, "name": "x"})
    assert dup.status_code == 409
    listing = api.get("/api/v1/products", headers=login("viewer@demo.example")).json()["items"]
    assert {p["product_code"] for p in listing} == {"IS-2000", "HMI-20", "IS-3000"}


@pytest.mark.ac("AC-TRK-01-2")
def test_product_csv_reports_rows_and_is_idempotent(
    api: TestClient, login: Login, app: Connection
) -> None:
    h = login("security@demo.example")

    def send(key: str | None = None, content: bytes = PRODUCT_CSV.encode()):
        hh = {**h, **({"Idempotency-Key": key} if key else {})}
        return api.post(
            "/api/v1/products/import",
            headers=hh,
            files={"file": ("products.csv", content, "text/csv")},
        )

    first = send()
    assert first.status_code == 200, first.text
    r = first.json()
    assert (r["total"], r["created"], r["failed"], r["replayed"]) == (5, 2, 3, False)
    assert sorted(e["row_no"] for e in r["errors"]) == [4, 5, 6]
    second = send()
    assert second.json()["replayed"] is True and second.json()["created"] == 2
    assert second.json()["errors"] == r["errors"]
    set_org(app, DEMO)
    q = "SELECT count(*) FROM product WHERE code IN ('IS-4000','PK-1')"
    assert app.execute(text(q)).scalar() == 2
    q = "SELECT count(*) FROM import_batch WHERE entity_type='product'"
    assert app.execute(text(q)).scalar() == 1
    third = send("other-key")  # 다른 키 = 새 배치. 이미 있는 코드는 행 오류
    assert third.json()["created"] == 0 and third.json()["replayed"] is False
    bad = send(content=b"code,name,type,price\nA,B,process,3\n")
    assert bad.status_code == 400 and bad.json()["code"] == "unknown_column"
    assert (
        api.post(
            "/api/v1/products/import",
            headers=login("dev@demo.example"),
            files={"file": ("p.csv", PRODUCT_CSV.encode(), "text/csv")},
        ).status_code
        == 403
    )


@pytest.mark.ac("AC-TRK-02-1")
def test_acceptance_product_to_target_auto_expansion(
    api: TestClient, login: Login, app: Connection
) -> None:
    admin = login("security@demo.example")
    api.post("/api/v1/products", headers=admin, json=NEW_PRODUCT)
    pid = _baseline_id(api, admin, "IEC62443-4-2")
    res = api.post(
        "/api/v1/targets",
        headers=admin,
        json={
            "code": "T-IS3000-SL2",
            "name": "IS-3000 SL-2",
            "product": "IS-3000",
            "profile_id": pid,
            "scheme": "IECEE_CB",
            "target_level": 2,
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["target_code"] == "T-IS3000-SL2" and body["product_code"] == "IS-3000"
    n = app.execute(
        text("SELECT count(*) FROM profile_control WHERE profile_id=:p"), {"p": pid}
    ).scalar()
    assert body["control_count"] == n
    prog = api.get("/api/v1/targets/T-IS3000-SL2/progress", headers=admin).json()
    assert prog["progress_pct"] == 0.0 and prog["gap_count"] == n and prog["total"] == n
    by_id = api.get(f"/api/v1/targets/{body['target_id']}", headers=admin).json()
    assert by_id["target_code"] == "T-IS3000-SL2" and by_id["progress_pct"] == 0.0
    dash = api.get("/api/v1/dashboard", headers=admin).json()["targets"]
    dash = {t["target_code"]: t for t in dash}
    assert (dash["T-SDLA"]["progress_pct"], dash["T-SDLA"]["gap_count"]) == (38.3, 29)
    assert (dash["T-IS2000-SL2"]["progress_pct"], dash["T-IS2000-SL2"]["gap_count"]) == (20.8, 42)
    assert dash["T-IS3000-SL2"]["progress_pct"] == 0.0
    again = {"code": "T-IS3000-SL2", "profile_id": pid, "scheme": "IECEE_CB"}
    assert api.post("/api/v1/targets", headers=admin, json=again).status_code == 409


@pytest.mark.ac("AC-TRK-02-2")
def test_target_patch_keeps_cert_body_number_validity(api: TestClient, login: Login) -> None:
    admin = login("security@demo.example")
    res = api.patch(
        "/api/v1/targets/T-IS2000-SL2",
        headers=admin,
        json={"cert_body": "ISASecure", "cert_no": "CSA-2027-001", "valid_until": "2029-12-31"},
    )
    assert res.status_code == 200, res.text
    got = api.get("/api/v1/targets/T-IS2000-SL2", headers=login("viewer@demo.example")).json()
    assert (got["cert_body"], got["cert_no"], got["valid_until"]) == (
        "ISASecure",
        "CSA-2027-001",
        "2029-12-31",
    )
    assert got["product_code"] == "IS-2000"
    res = api.patch("/api/v1/targets/T-IS2000-SL2", headers=admin, json={"status": "bogus"})
    assert res.status_code == 422


@pytest.mark.ac("AC-ACC-01-5")
def test_viewer_writes_are_forbidden_and_change_nothing(
    api: TestClient, login: Login, app: Connection
) -> None:
    v = login("viewer@demo.example")
    pid = _baseline_id(api, v, "IEC62443-4-2")
    first = api.get("/api/v1/targets/T-SDLA/controls?limit=1", headers=v).json()["items"][0]
    tc = first["target_control_id"]
    calls = [
        ("post", "/api/v1/products", {"code": "V-1", "name": "v", "type": "process"}),
        ("post", "/api/v1/targets", {"code": "T-V", "profile_id": pid, "scheme": "IECEE_CB"}),
        ("patch", "/api/v1/targets/T-SDLA", {"cert_body": "x"}),
        ("patch", f"/api/v1/target-controls/{tc}", {"status": "done"}),
        ("post", f"/api/v1/target-controls/{tc}/exclusion", {"action": "request", "reason": "x"}),
        ("post", "/api/v1/tasks", {"target": "T-SDLA", "title": "t"}),
    ]
    for method, url, body in calls:
        kw = {"json": body} if body is not None else {}
        res = getattr(api, method)(url, headers=v, **kw)
        assert res.status_code == 403, (url, res.text)
    set_org(app, DEMO)
    assert app.execute(text("SELECT count(*) FROM product WHERE code='V-1'")).scalar() == 0
    q = "SELECT count(*) FROM audit_event WHERE actor_member_id='00000000-0000-0000-0000-0000000a0005'"
    assert app.execute(text(q)).scalar() == 0


@pytest.mark.ac("AC-ACC-01-4")
def test_other_org_targets_products_and_rows_are_404(api: TestClient, login: Login) -> None:
    other = login("admin@other.example")
    mine = login("security@demo.example")
    tid = api.get("/api/v1/targets/T-SDLA", headers=mine).json()["target_id"]
    pid = api.get("/api/v1/products/IS-2000", headers=mine).json()["product_id"]
    first = api.get("/api/v1/targets/T-SDLA/controls?limit=1", headers=mine).json()["items"][0]
    tc = first["target_control_id"]
    for url in (
        f"/api/v1/targets/{tid}",
        "/api/v1/targets/T-SDLA",
        f"/api/v1/targets/{tid}/progress",
        f"/api/v1/targets/{tid}/controls",
        f"/api/v1/products/{pid}",
        "/api/v1/products/IS-2000",
        f"/api/v1/target-controls/{tc}",
        f"/api/v1/tasks/{uuid4()}",
    ):
        res = api.get(url, headers=other)
        assert res.status_code == 404 and res.json()["code"] == "not_found", url
    res = api.patch(f"/api/v1/target-controls/{tc}", headers=other, json={"status": "done"})
    assert res.status_code == 404
    body = {"action": "request", "reason": "x"}
    res = api.post(f"/api/v1/target-controls/{tc}/exclusion", headers=other, json=body)
    assert res.status_code == 404
    targets = api.get("/api/v1/targets", headers=other).json()["items"]
    assert [t["target_code"] for t in targets] == ["T-OTHER"]
