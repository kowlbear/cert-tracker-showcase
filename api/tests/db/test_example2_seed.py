"""예시 2 시드(TÜV SÜD 자체 인증 경로, 가상 회사)를 얹어도 데모 기준 수치는 그대로다 (ADR-017).

롤백이 안 되므로 템플릿 복제 DB(example2_db)를 쓴다.
"""

from decimal import Decimal

from sqlalchemy import text

from tests.db.conftest import DEMO, EXAMPLE2, OWNER, make_engine, set_org


def _progress(db: str, org) -> dict[str, tuple]:
    eng = make_engine("app_user", db)
    try:
        with eng.connect() as conn, conn.begin():
            set_org(conn, org)
            rows = conn.execute(
                text("select target_code, progress_pct, gap_count from v_target_progress")
            )
            return {r.target_code: (r.progress_pct, r.gap_count) for r in rows}
    finally:
        eng.dispose()


def test_demo_numbers_unchanged_after_example2_seed(example2_db: str) -> None:
    demo = _progress(example2_db, DEMO)
    assert demo == {"T-SDLA": (Decimal("38.3"), 29), "T-IS2000-SL2": (Decimal("20.8"), 42)}


def test_example2_org_sees_only_own_data(example2_db: str) -> None:
    # 아래 수치는 문서 기준 수치가 아니라 현재 예시 2 시드의 회귀 고정용 값이다.
    e2 = _progress(example2_db, EXAMPLE2)
    assert set(e2) == {"E2-SDL", "E2-NS500-SL2"}
    assert e2["E2-SDL"] == (Decimal("46.8"), 25)
    assert e2["E2-NS500-SL2"] == (Decimal("26.4"), 39)
    eng = make_engine("app_user", example2_db)
    try:
        with eng.connect() as conn, conn.begin():
            set_org(conn, EXAMPLE2)
            assert conn.scalar(text("select count(*) from evidence")) == 12
            assert conn.scalar(text("select count(*) from task where milestone")) == 8
    finally:
        eng.dispose()


def test_example2_targets_follow_tuvsud_rules(example2_db: str) -> None:
    """두 목표 모두 TUVSUD_mark이고, 4-2 목표는 선행 4-1 목표를 두며, 지금 규칙에 맞는다."""
    from app.services.scheme_rules import Prereq, target_issues

    eng = make_engine(OWNER, example2_db)
    try:
        with eng.connect() as conn:
            rows = conn.execute(
                text(
                    "select t.code, t.scheme, t.standard, t.target_level,"
                    " p.code as pre_code, p.scheme as pre_scheme, p.standard as pre_standard"
                    " from certification_target t"
                    " left join certification_target p on p.id = t.prerequisite_target_id"
                    " where t.organization_id = :o"
                ),
                {"o": str(EXAMPLE2)},
            ).all()
            excl = conn.execute(
                text(
                    "select c.code, tc.exclusion_basis from target_control tc"
                    " join control c on c.id = tc.control_id"
                    " where tc.organization_id = :o and not tc.applicable"
                ),
                {"o": str(EXAMPLE2)},
            ).all()
    finally:
        eng.dispose()
    by_code = {r.code: r for r in rows}
    assert {r.scheme for r in rows} == {"TUVSUD_mark"}
    assert by_code["E2-SDL"].target_level == 2
    assert by_code["E2-NS500-SL2"].pre_code == "E2-SDL"
    for r in rows:
        pre = Prereq(r.pre_code, r.pre_scheme, r.pre_standard) if r.pre_code else None
        assert target_issues(r.scheme, r.standard, r.target_level, pre) == [], r.code
    # 범위 축소 제외는 막혀 있으므로 제외는 "해당 없음"뿐이다
    assert [(c, b) for c, b in excl] == [("CR 2.2", "not_applicable")]
