"""인증 스킴 규칙·제외 근거·CRA 제품 분류 (ADR-016, AC-TRK-01-3·02-3·06-3)."""

from collections.abc import Callable
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from app.errors import ApiError
from app.services.scheme_rules import (
    RULES_VERSION,
    SCHEME_RULES,
    Prereq,
    check_exclusion,
    check_prerequisite,
    check_target,
    target_issues,
)
from tests.db.conftest import DEMO, M_ADMIN, set_org

Login = Callable[[str], dict[str, str]]


def _baseline_id(api: TestClient, h: dict[str, str], standard: str) -> str:
    items = api.get("/api/v1/profiles", headers=h).json()["items"]
    return next(p["id"] for p in items if p["standard"] == standard)


def _tc(api: TestClient, h: dict[str, str], target: str, control: str) -> dict:
    rows = api.get(f"/api/v1/targets/{target}/controls?limit=500", headers=h).json()["items"]
    return next(r for r in rows if r["control_code"] == control)


def _isasecure_pair(api: TestClient, admin: dict[str, str]) -> None:
    """ISASecure 경로 목표 한 쌍: 4-1 SDLA(ML-3) → 4-2 CSA(선행 연결)."""
    pid41 = _baseline_id(api, admin, "IEC62443-4-1")
    pid42 = _baseline_id(api, admin, "IEC62443-4-2")
    sdla = {
        "code": "T-SDLA-ML3",
        "profile_id": pid41,
        "scheme": "ISASecure_SDLA",
        "target_level": 3,
    }
    assert api.post("/api/v1/targets", headers=admin, json=sdla).status_code == 201
    csa = {
        "code": "T-CSA-SL2",
        "product": "IS-2000",
        "profile_id": pid42,
        "scheme": "ISASecure_CSA",
        "prerequisite": "T-SDLA-ML3",
    }
    res = api.post("/api/v1/targets", headers=admin, json=csa)
    assert res.status_code == 201, res.text


# ---------- 규칙 표 (DB 없이) ----------


def test_rule_table_covers_every_scheme_literal() -> None:
    from typing import get_args

    from app.schemas.tracking import Scheme

    assert set(get_args(Scheme)) == set(SCHEME_RULES)


@pytest.mark.parametrize(
    ("scheme", "standard", "level", "ok"),
    [
        ("ISASecure_SDLA", "IEC62443-4-1", 1, False),  # SDLA는 ML-2 이상(SDLA 3.0.1, ADR-017)
        ("ISASecure_SDLA", "IEC62443-4-1", 2, True),
        ("ISASecure_SDLA", "IEC62443-4-1", 3, True),
        ("ISASecure_SDLA", "IEC62443-4-2", 3, False),  # SDLA는 4-1 전용
        ("ISASecure_CSA", "IEC62443-4-2", 2, True),
        ("ISASecure_CSA", "IEC62443-4-1", 2, False),
        ("IECEE_CB", "IEC62443-4-1", 2, True),
        ("IECEE_CB", "IEC62443-4-2", 1, True),
        ("self_assessment", "IEC62443-4-1", 1, True),
        ("TUVSUD_mark", "IEC62443-4-1", 1, False),  # TÜV SÜD 4-1은 ML-2 이상(PPP 15002C)
        ("TUVSUD_mark", "IEC62443-4-1", 2, True),
        ("TUVSUD_mark", "IEC62443-4-2", 1, True),  # 4-2 SL 하한은 일반 값 1
        ("TUVSUD_mark", "IEC62443-4-2", 2, True),
        ("TUVSUD_mark", "IEC62443-2-4", 2, False),  # 앱이 다루지 않는 표준
    ],
)
def test_check_target_combinations(scheme: str, standard: str, level: int, ok: bool) -> None:
    if ok:
        check_target(scheme, standard, level)
    else:
        with pytest.raises(ApiError) as e:
            check_target(scheme, standard, level)
        assert e.value.status_code == 422 and e.value.code == "scheme_mismatch"


def test_check_exclusion_scope_only_where_allowed() -> None:
    for scheme in ("ISASecure_SDLA", "ISASecure_CSA", "ISASecure_SSA", "TUVSUD_mark"):
        check_exclusion(scheme, "not_applicable")
        with pytest.raises(ApiError) as e:
            check_exclusion(scheme, "scope")
        assert e.value.code == "scope_exclusion_not_allowed"
    for scheme in ("IECEE_CB", "TUV_mark", "self_assessment"):
        check_exclusion(scheme, "scope")


# ---------- 인증 목표 생성 ----------


@pytest.mark.ac("AC-TRK-02-3")
def test_target_with_wrong_scheme_level_is_rejected_and_stores_nothing(
    api: TestClient, login: Login, app: Connection
) -> None:
    admin = login("security@demo.example")
    pid41 = _baseline_id(api, admin, "IEC62443-4-1")  # 기준선 ML-2
    bad = [
        {"code": "T-SDLA-ML1", "profile_id": pid41, "scheme": "ISASecure_SDLA", "target_level": 1},
        {"code": "T-TUV-ML1", "profile_id": pid41, "scheme": "TUVSUD_mark", "target_level": 1},
        {"code": "T-CSA-41", "profile_id": pid41, "scheme": "ISASecure_CSA", "target_level": 2},
    ]
    for body in bad:
        res = api.post("/api/v1/targets", headers=admin, json=body)
        assert res.status_code == 422, res.text
        assert res.json()["code"] == "scheme_mismatch"
    set_org(app, DEMO)
    n = app.execute(
        text(
            "SELECT count(*) FROM certification_target WHERE code IN ('T-SDLA-ML1','T-TUV-ML1','T-CSA-41')"
        )
    ).scalar()
    assert n == 0

    ok3 = {"code": "T-SDLA-ML3", "profile_id": pid41, "scheme": "ISASecure_SDLA", "target_level": 3}
    res = api.post("/api/v1/targets", headers=admin, json=ok3)
    assert res.status_code == 201, res.text
    assert res.json()["target_level"] == 3
    cb = {"code": "T-CB-ML2", "profile_id": pid41, "scheme": "IECEE_CB"}
    res = api.post("/api/v1/targets", headers=admin, json=cb)
    assert res.status_code == 201 and res.json()["target_level"] == 2


def test_seed_targets_keep_baseline_numbers(api: TestClient, login: Login) -> None:
    """규칙은 새 목표에만 적용한다. 평가 기준 시드의 수치는 그대로다."""
    dash = api.get("/api/v1/dashboard", headers=login("security@demo.example")).json()["targets"]
    dash = {t["target_code"]: t for t in dash}
    assert (dash["T-SDLA"]["progress_pct"], dash["T-SDLA"]["gap_count"]) == (38.3, 29)
    assert (dash["T-IS2000-SL2"]["progress_pct"], dash["T-IS2000-SL2"]["gap_count"]) == (20.8, 42)


# ---------- 제외 근거 ----------


@pytest.mark.ac("AC-TRK-06-3")
def test_scope_exclusion_rejected_on_isasecure_target(
    api: TestClient, login: Login, app: Connection
) -> None:
    admin = login("security@demo.example")
    _isasecure_pair(api, admin)  # T-SDLA-ML3(SDLA) → T-CSA-SL2(CSA)
    ed = login("dev@demo.example")
    row = _tc(api, ed, "T-CSA-SL2", "CR 1.11")
    url = f"/api/v1/target-controls/{row['target_control_id']}/exclusion"
    res = api.post(
        url, headers=ed, json={"action": "request", "reason": "범위 축소", "basis": "scope"}
    )
    assert res.status_code == 422 and res.json()["code"] == "scope_exclusion_not_allowed"
    set_org(app, DEMO)
    r = app.execute(
        text("SELECT exclusion_requested_by, exclusion_basis FROM target_control WHERE id=:i"),
        {"i": row["target_control_id"]},
    ).one()
    assert r.exclusion_requested_by is None and r.exclusion_basis is None

    res = api.post(url, headers=ed, json={"action": "request", "reason": "해당 기능 없음"})
    assert res.status_code == 200, res.text
    assert res.json()["exclusion_basis"] == "not_applicable"
    payload = app.execute(
        text(
            "SELECT payload FROM audit_event WHERE action='exclusion.request' "
            "ORDER BY id DESC LIMIT 1"
        )
    ).scalar()
    assert payload["basis"] == "not_applicable"
    assert payload["rules_version"] == RULES_VERSION

    res = api.post(url, headers=admin, json={"action": "reject", "reason": "다시 검토"})
    assert res.status_code == 200 and res.json()["exclusion_basis"] is None


def test_scope_exclusion_allowed_on_cb_target(api: TestClient, login: Login) -> None:
    admin = login("security@demo.example")
    pid42 = _baseline_id(api, admin, "IEC62443-4-2")
    body = {"code": "T-CB-SL2", "product": "IS-2000", "profile_id": pid42, "scheme": "IECEE_CB"}
    assert api.post("/api/v1/targets", headers=admin, json=body).status_code == 201
    row = _tc(api, admin, "T-CB-SL2", "CR 1.11")
    url = f"/api/v1/target-controls/{row['target_control_id']}/exclusion"
    req = {"action": "request", "reason": "1차 인증 범위에서 제외", "basis": "scope"}
    res = api.post(url, headers=login("dev@demo.example"), json=req)
    assert res.status_code == 200, res.text
    res = api.post(url, headers=admin, json={"action": "approve", "reason": "승인"})
    assert res.status_code == 200
    assert res.json()["status"] == "excluded" and res.json()["exclusion_basis"] == "scope"


# ---------- CRA 제품 분류 ----------


@pytest.mark.ac("AC-TRK-01-3")
def test_cra_class_values_basis_and_decision_record(
    api: TestClient, login: Login, app: Connection
) -> None:
    admin = login("security@demo.example")
    base = {
        "code": "IS-5000",
        "name": "IS-5000",
        "type": "digital_product",
        "component_type": "NDR",
    }
    res = api.post("/api/v1/products", headers=admin, json={**base, "cra_class": "class 1"})
    assert res.status_code == 422
    res = api.post("/api/v1/products", headers=admin, json={**base, "cra_class": "important_1"})
    assert res.status_code == 422 and res.json()["code"] == "basis_required"
    res = api.post(
        "/api/v1/products",
        headers=admin,
        json={**base, "cra_class": "important_1", "cra_class_basis": "부속서 III 1등급: 스위치"},
    )
    assert res.status_code == 201, res.text
    p = res.json()
    assert p["cra_class"] == "important_1" and p["cra_class_decided_by"] == M_ADMIN
    assert p["cra_class_decided_at"]

    url = "/api/v1/products/IS-5000/cra-class"
    body = {"cra_class": "important_2", "basis": "방화벽 기능이 주 기능 (법무 검토)"}
    assert api.put(url, headers=login("dev@demo.example"), json=body).status_code == 403
    assert api.put(url, headers=admin, json={"cra_class": "important_2"}).status_code == 422
    res = api.put(url, headers=admin, json=body)
    assert res.status_code == 200 and res.json()["cra_class"] == "important_2"
    set_org(app, DEMO)
    payload = app.execute(
        text(
            "SELECT payload FROM audit_event WHERE action='product.cra_class' ORDER BY id DESC LIMIT 1"
        )
    ).scalar()
    assert payload["before"]["cra_class"] == "important_1"
    assert payload["after"]["cra_class"] == "important_2"

    res = api.put(url, headers=admin, json={"cra_class": None})
    assert res.status_code == 200
    assert res.json()["cra_class"] is None and res.json()["cra_class_decided_by"] is None


def test_cra_class_check_constraint_in_db(app: Connection) -> None:
    set_org(app, DEMO)
    with pytest.raises(Exception, match="product_cra_class_check"):
        with app.begin_nested():
            app.execute(text("UPDATE product SET cra_class='class I' WHERE code='IS-2000'"))


def test_product_csv_validates_cra_class(api: TestClient, login: Login) -> None:
    csv_text = (
        "code,name,type,component_type,cra_class,cra_class_basis,notes\n"
        "C-1,좋은 행,digital_product,NDR,important_1,부속서 III 1등급,\n"
        "C-2,잘못된 값,digital_product,NDR,class I,근거,\n"
        "C-3,근거 없음,digital_product,NDR,important_1,,\n"
        "C-4,미판정,digital_product,NDR,,,\n"
        "C-5,근거만,digital_product,NDR,,남은 근거,\n"
    )
    res = api.post(
        "/api/v1/products/import",
        headers=login("security@demo.example"),
        files={"file": ("p.csv", csv_text.encode(), "text/csv")},
    )
    assert res.status_code == 200, res.text
    rep = res.json()
    assert (rep["created"], rep["failed"]) == (3, 2)
    errors = {e["code"]: e["error"] for e in rep["errors"]}
    assert "cra_class" in errors["C-2"] and "cra_class_basis" in errors["C-3"]
    # 분류가 없으면 근거도 저장하지 않는다(API 경로와 같게)
    c5 = api.get("/api/v1/products/C-5", headers=login("security@demo.example")).json()
    assert (c5["cra_class"], c5["cra_class_basis"]) == (None, None)


# ---------- 선행 목표 (C10) ----------


def test_prerequisite_rules_without_db() -> None:
    sdla = Prereq("A", "ISASecure_SDLA", "IEC62443-4-1")
    cb41 = Prereq("B", "IECEE_CB", "IEC62443-4-1")
    p42 = Prereq("C", "IECEE_CB", "IEC62443-4-2")
    check_prerequisite("ISASecure_CSA", "IEC62443-4-2", sdla)
    check_prerequisite("IECEE_CB", "IEC62443-4-2", None)  # CB는 선행 목표가 선택
    check_prerequisite("IECEE_CB", "IEC62443-4-2", cb41)
    cases = [
        ("ISASecure_CSA", "IEC62443-4-2", None, "prerequisite_required"),
        ("ISASecure_CSA", "IEC62443-4-2", cb41, "prerequisite_required"),
        ("IECEE_CB", "IEC62443-4-2", p42, "prerequisite_invalid"),
        ("IECEE_CB", "IEC62443-4-1", cb41, "prerequisite_invalid"),
    ]
    for scheme, standard, pre, code in cases:
        with pytest.raises(ApiError) as e:
            check_prerequisite(scheme, standard, pre)
        assert e.value.code == code
    issues = target_issues("ISASecure_SDLA", "IEC62443-4-1", 1, None)
    assert [i["code"] for i in issues] == ["scheme_mismatch"]


def test_tuvsud_prerequisite_rules_without_db() -> None:
    """TÜV SÜD 자체 인증: 4-2·3-3에는 선행 4-1 목표가 필요하고, 선행 목표의 스킴은 묻지 않는다(ADR-017)."""
    cb41 = Prereq("B", "IECEE_CB", "IEC62443-4-1")
    tuv41 = Prereq("T", "TUVSUD_mark", "IEC62443-4-1")
    p42 = Prereq("C", "TUVSUD_mark", "IEC62443-4-2")
    check_prerequisite("TUVSUD_mark", "IEC62443-4-1", None)  # 4-1 목표 자체는 선행 목표가 없다
    check_prerequisite("TUVSUD_mark", "IEC62443-4-2", tuv41)
    check_prerequisite("TUVSUD_mark", "IEC62443-4-2", cb41)  # 다른 스킴의 4-1 목표도 된다
    cases = [
        ("TUVSUD_mark", "IEC62443-4-2", None, "prerequisite_required"),
        ("TUVSUD_mark", "IEC62443-3-3", None, "prerequisite_required"),
        ("TUVSUD_mark", "IEC62443-4-2", p42, "prerequisite_invalid"),
    ]
    for scheme, standard, pre, code in cases:
        with pytest.raises(ApiError) as e:
            check_prerequisite(scheme, standard, pre)
        assert e.value.code == code
    assert target_issues("TUVSUD_mark", "IEC62443-4-2", 2, tuv41) == []
    issues = target_issues("TUVSUD_mark", "IEC62443-4-1", 1, None)
    assert [i["code"] for i in issues] == ["scheme_mismatch"]
    assert "최소 2" in issues[0]["message"]


@pytest.mark.ac("AC-TRK-02-4")
def test_isasecure_csa_needs_sdla_prerequisite(
    api: TestClient, login: Login, app: Connection
) -> None:
    admin = login("security@demo.example")
    pid42 = _baseline_id(api, admin, "IEC62443-4-2")
    base = {
        "code": "T-CSA-X",
        "product": "IS-2000",
        "profile_id": pid42,
        "scheme": "ISASecure_CSA",
    }
    res = api.post("/api/v1/targets", headers=admin, json=base)
    assert res.status_code == 422 and res.json()["code"] == "prerequisite_required"
    # 시드의 T-SDLA는 IECEE CB라서 CSA의 선행 목표가 될 수 없다
    res = api.post("/api/v1/targets", headers=admin, json={**base, "prerequisite": "T-SDLA"})
    assert res.status_code == 422 and res.json()["code"] == "prerequisite_required"
    # 4-2 목표는 선행 목표가 될 수 없다
    cb = {**base, "scheme": "IECEE_CB", "prerequisite": "T-IS2000-SL2"}
    res = api.post("/api/v1/targets", headers=admin, json=cb)
    assert res.status_code == 422 and res.json()["code"] == "prerequisite_invalid"
    set_org(app, DEMO)
    n = app.execute(text("SELECT count(*) FROM certification_target WHERE code='T-CSA-X'")).scalar()
    assert n == 0

    _isasecure_pair(api, admin)
    t = api.get("/api/v1/targets/T-CSA-SL2", headers=admin).json()
    assert t["prerequisite_target_code"] == "T-SDLA-ML3" and t["rule_issues"] == []
    payload = app.execute(
        text(
            "SELECT payload FROM audit_event WHERE action='target.create' ORDER BY id DESC LIMIT 1"
        )
    ).scalar()
    assert payload["prerequisite"] == "T-SDLA-ML3"
    assert payload["rules_version"] == RULES_VERSION


def test_tuvsud_product_target_needs_4_1_prerequisite(
    api: TestClient, login: Login, app: Connection
) -> None:
    """TÜV SÜD 자체 인증 4-2 목표: 선행 4-1 목표가 필요하고 스킴은 묻지 않는다(ADR-017)."""
    admin = login("security@demo.example")
    pid41 = _baseline_id(api, admin, "IEC62443-4-1")
    pid42 = _baseline_id(api, admin, "IEC62443-4-2")
    base = {"code": "T-TUV-SL2", "product": "IS-2000", "profile_id": pid42, "scheme": "TUVSUD_mark"}
    res = api.post("/api/v1/targets", headers=admin, json=base)
    assert res.status_code == 422 and res.json()["code"] == "prerequisite_required"
    set_org(app, DEMO)
    n = app.execute(text("SELECT count(*) FROM certification_target WHERE code='T-TUV-SL2'"))
    assert n.scalar() == 0
    # 시드의 T-SDLA(IECEE CB, ML-2)도 선행 목표가 될 수 있다
    res = api.post("/api/v1/targets", headers=admin, json={**base, "prerequisite": "T-SDLA"})
    assert res.status_code == 201, res.text
    assert res.json()["rule_issues"] == []
    tuv41 = {"code": "T-TUV-ML2", "profile_id": pid41, "scheme": "TUVSUD_mark", "target_level": 2}
    res = api.post("/api/v1/targets", headers=admin, json=tuv41)
    assert res.status_code == 201 and res.json()["target_level"] == 2
    res = api.patch("/api/v1/targets/T-TUV-SL2", headers=admin, json={"prerequisite": None})
    assert res.status_code == 422 and res.json()["code"] == "prerequisite_required"
    # 거부된 수정은 아무것도 바꾸지 않는다(선행 연결 유지)
    t = api.get("/api/v1/targets/T-TUV-SL2", headers=admin).json()
    assert t["prerequisite_target_code"] == "T-SDLA"


def test_seed_prerequisite_and_patch_link(api: TestClient, login: Login, app: Connection) -> None:
    admin = login("security@demo.example")
    t = api.get("/api/v1/targets/T-IS2000-SL2", headers=admin).json()
    assert (t["scheme"], t["prerequisite_target_code"], t["rule_issues"]) == (
        "IECEE_CB",
        "T-SDLA",
        [],
    )
    url = "/api/v1/targets/T-IS2000-SL2"
    res = api.patch(url, headers=admin, json={"prerequisite": None})
    assert res.status_code == 200 and res.json()["prerequisite_target_code"] is None
    res = api.patch(url, headers=admin, json={"prerequisite": "T-IS2000-SL2"})
    assert res.status_code == 422 and res.json()["code"] == "prerequisite_invalid"
    res = api.patch(url, headers=admin, json={"prerequisite": "T-SDLA"})
    assert res.status_code == 200 and res.json()["prerequisite_target_code"] == "T-SDLA"
    set_org(app, DEMO)
    payload = app.execute(
        text(
            "SELECT payload FROM audit_event WHERE action='target.update' ORDER BY id DESC LIMIT 1"
        )
    ).scalar()
    assert payload["changes"]["prerequisite"] == [None, "T-SDLA"]
    assert payload["rules_version"] == RULES_VERSION


def test_rule_change_flags_existing_target_without_blocking(
    api: TestClient, login: Login, app: Connection
) -> None:
    """규칙 변경 전에 만든 목표가 지금 규칙에 맞지 않으면 거부하지 않고 rule_issues로 알린다."""
    set_org(app, DEMO)
    # 4-1 목표를 4-2 전용 스킴(CSA)으로 바꿔 규칙 불일치를 만든다(SDLA ML-2는 ADR-017부터 규칙에 맞음)
    app.execute(text("UPDATE certification_target SET scheme='ISASecure_CSA' WHERE code='T-SDLA'"))
    admin = login("security@demo.example")
    t = api.get("/api/v1/targets/T-SDLA", headers=admin).json()
    assert [i["code"] for i in t["rule_issues"]] == ["scheme_mismatch", "prerequisite_required"]
    # 다른 필드 수정은 막지 않는다
    res = api.patch("/api/v1/targets/T-SDLA", headers=admin, json={"cert_body": "미정(재확인)"})
    assert res.status_code == 200, res.text
    # 진척 수치는 그대로다
    dash = api.get("/api/v1/dashboard", headers=admin).json()["targets"]
    sdla = next(d for d in dash if d["target_code"] == "T-SDLA")
    assert (sdla["progress_pct"], sdla["gap_count"]) == (38.3, 29)


def test_scheme_rules_endpoint(api: TestClient, login: Login) -> None:
    res = api.get("/api/v1/scheme-rules", headers=login("viewer@demo.example"))
    assert res.status_code == 200
    body = res.json()
    assert body["version"] == RULES_VERSION and body["checked_on"] and body["sources"]
    assert body["rules"]["ISASecure_CSA"]["prerequisite_scheme"] == "ISASecure_SDLA"
    assert body["rules"]["IECEE_CB"]["scope_exclusion"] is True
    tuv = body["rules"]["TUVSUD_mark"]
    assert (tuv["process_min_level"], tuv["prerequisite_required"], tuv["scope_exclusion"]) == (
        2,
        True,
        False,
    )
    assert (tuv["validity_years_max"], tuv["surveillance_months"]) == (3, 12)
    assert body["rules"]["ISASecure_SDLA"]["min_level"] == 2
    assert set(body["rules"]) == set(SCHEME_RULES)


# ---------- 선행 목표 경계 사례 (ADR-016 결정 6) ----------


def _target_row(app: Connection, code: str) -> tuple:
    set_org(app, DEMO)
    q = "SELECT prerequisite_target_id, name FROM certification_target WHERE code=:c"
    return tuple(app.execute(text(q), {"c": code}).one())


def _audit_count(app: Connection, action: str) -> int:
    set_org(app, DEMO)
    q = "SELECT count(*) FROM audit_event WHERE action=:a"
    return app.execute(text(q), {"a": action}).scalar() or 0


def test_prerequisite_of_other_org_is_404(api: TestClient, login: Login, app: Connection) -> None:
    """다른 회사의 목표 코드는 RLS로 보이지 않으므로 없는 것과 같다(404)."""
    admin = login("security@demo.example")
    pid42 = _baseline_id(api, admin, "IEC62443-4-2")
    body = {"code": "T-X1", "profile_id": pid42, "scheme": "IECEE_CB", "prerequisite": "T-OTHER"}
    res = api.post("/api/v1/targets", headers=admin, json=body)
    assert res.status_code == 404 and res.json()["code"] == "not_found"
    res = api.patch("/api/v1/targets/T-IS2000-SL2", headers=admin, json={"prerequisite": "T-OTHER"})
    assert res.status_code == 404
    # 반대 방향: 타사 관리자가 우리 회사의 T-SDLA를 선행으로 줄 수 없다
    other = login("admin@other.example")
    res = api.patch("/api/v1/targets/T-OTHER", headers=other, json={"prerequisite": "T-SDLA"})
    assert res.status_code == 404
    assert _target_row(app, "T-IS2000-SL2")[0] is not None  # 기존 연결은 그대로
    n = app.execute(text("SELECT count(*) FROM certification_target WHERE code='T-X1'")).scalar()
    assert n == 0


def test_unknown_prerequisite_code_is_404(api: TestClient, login: Login) -> None:
    admin = login("security@demo.example")
    url = "/api/v1/targets/T-IS2000-SL2"
    res = api.patch(url, headers=admin, json={"prerequisite": "T-NOPE"})
    assert res.status_code == 404 and res.json()["code"] == "not_found"
    res = api.patch(url, headers=admin, json={"prerequisite": str(uuid4())})
    assert res.status_code == 404
    assert api.get(url, headers=admin).json()["prerequisite_target_code"] == "T-SDLA"


def test_prerequisite_patch_needs_admin(api: TestClient, login: Login, app: Connection) -> None:
    before = _target_row(app, "T-IS2000-SL2")
    for email in ("viewer@demo.example", "dev@demo.example"):  # viewer, editor
        h = login(email)
        for body in ({"prerequisite": None}, {"prerequisite": "T-SDLA"}):
            res = api.patch("/api/v1/targets/T-IS2000-SL2", headers=h, json=body)
            assert res.status_code == 403, (email, res.text)
    assert _target_row(app, "T-IS2000-SL2") == before


def test_prerequisite_on_4_1_target_is_invalid_via_patch(
    api: TestClient, login: Login, app: Connection
) -> None:
    admin = login("security@demo.example")
    pid41 = _baseline_id(api, admin, "IEC62443-4-1")
    body = {"code": "T-PROC-B", "profile_id": pid41, "scheme": "IECEE_CB", "target_level": 2}
    assert api.post("/api/v1/targets", headers=admin, json=body).status_code == 201
    res = api.patch("/api/v1/targets/T-PROC-B", headers=admin, json={"prerequisite": "T-SDLA"})
    assert res.status_code == 422 and res.json()["code"] == "prerequisite_invalid"
    assert _target_row(app, "T-PROC-B")[0] is None
    res = api.patch("/api/v1/targets/T-PROC-B", headers=admin, json={"prerequisite": None})
    assert res.status_code == 200


def test_patch_without_prerequisite_keeps_link_and_same_value_makes_no_diff(
    api: TestClient, login: Login, app: Connection
) -> None:
    admin = login("security@demo.example")
    url = "/api/v1/targets/T-IS2000-SL2"
    res = api.patch(url, headers=admin, json={"cert_body": "검토 기관"})
    assert res.status_code == 200
    assert res.json()["prerequisite_target_code"] == "T-SDLA"  # 안 보내면 유지
    base = _audit_count(app, "target.update")
    # 같은 값을 다시 보내도 감사 이벤트가 생기지 않는다
    res = api.patch(url, headers=admin, json={"prerequisite": "T-SDLA"})
    assert res.status_code == 200 and res.json()["prerequisite_target_code"] == "T-SDLA"
    res = api.patch(url, headers=admin, json={"prerequisite": "T-SDLA", "cert_body": "검토 기관"})
    assert res.status_code == 200
    sdla_id = api.get("/api/v1/targets/T-SDLA", headers=admin).json()["target_id"]
    api.patch(url, headers=admin, json={"prerequisite": sdla_id})  # UUID로 줘도 같은 값
    assert _audit_count(app, "target.update") == base


def test_csa_prerequisite_cannot_be_unlinked(
    api: TestClient, login: Login, app: Connection
) -> None:
    admin = login("security@demo.example")
    _isasecure_pair(api, admin)
    before = _target_row(app, "T-CSA-SL2")
    res = api.patch("/api/v1/targets/T-CSA-SL2", headers=admin, json={"prerequisite": None})
    assert res.status_code == 422 and res.json()["code"] == "prerequisite_required"
    assert _target_row(app, "T-CSA-SL2") == before


def test_failed_patch_applies_nothing(api: TestClient, login: Login, app: Connection) -> None:
    """검사에 걸린 PATCH는 선행 연결도 다른 필드도 바꾸지 않고 감사 이벤트도 남기지 않는다."""
    admin = login("security@demo.example")
    url = "/api/v1/targets/T-IS2000-SL2"
    before = _target_row(app, "T-IS2000-SL2")
    base = _audit_count(app, "target.update")
    for body in (
        {"prerequisite": None, "name": None},  # name은 비울 수 없다
        {"prerequisite": None, "status": None},
        {"prerequisite": "T-IS2000-SL2", "cert_body": "x"},  # 자기 자신
    ):
        res = api.patch(url, headers=admin, json=body)
        assert res.status_code == 422, (body, res.text)
        assert api.get(url, headers=admin).json()["prerequisite_target_code"] == "T-SDLA"
    assert _target_row(app, "T-IS2000-SL2") == before
    assert _audit_count(app, "target.update") == base


def test_target_list_query_count_does_not_grow_with_targets(
    api: TestClient, login: Login, app: Connection
) -> None:
    """rule_issues·선행 목표 코드는 조인 결과로 계산한다(목표마다 쿼리를 더 보내지 않는다)."""
    from sqlalchemy import event

    admin = login("security@demo.example")

    def count_queries() -> int:
        n = 0

        def bump(*_a: object) -> None:
            nonlocal n
            n += 1

        event.listen(app, "before_cursor_execute", bump)
        try:
            assert api.get("/api/v1/targets", headers=admin).status_code == 200
        finally:
            event.remove(app, "before_cursor_execute", bump)
        return n

    few = count_queries()
    pid41 = _baseline_id(api, admin, "IEC62443-4-1")
    for i in range(4):
        body = {"code": f"T-N{i}", "profile_id": pid41, "scheme": "IECEE_CB", "target_level": 1}
        assert api.post("/api/v1/targets", headers=admin, json=body).status_code == 201
    assert count_queries() == few


def test_rule_wording_has_no_standard_text() -> None:
    """규칙 문구는 짧은 설명이다. 표준 본문 인용(요구사항 번호·요구문)을 넣지 않는다."""
    import re

    for rule in SCHEME_RULES.values():
        assert len(rule.note) <= 80
        assert not re.search(r"\b(SR|CR|SD|SM|SG|SI|DM|SVV)[ -]?\d", rule.note)
        assert "shall" not in rule.note.lower()
