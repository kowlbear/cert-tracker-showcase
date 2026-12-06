"""pilot 시드(목업)를 얹어도 데모 기준 수치는 그대로다. 롤백이 안 되므로 템플릿 복제 DB를 쓴다."""

from decimal import Decimal

import pytest
from sqlalchemy import text

from tests.db.conftest import DEMO, OWNER, PILOT, make_engine, set_org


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


@pytest.mark.ac("AC-DEV-02-2")
def test_demo_numbers_unchanged_after_pilot_seed(pilot_db: str) -> None:
    demo = _progress(pilot_db, DEMO)
    assert demo == {"T-SDLA": (Decimal("38.3"), 29), "T-IS2000-SL2": (Decimal("20.8"), 42)}


def test_pilot_org_sees_only_own_data(pilot_db: str) -> None:
    # 25.5, 17.0, 12건은 문서 기준 수치가 아니라 현재 pilot 시드의 회귀 고정용 값이다.
    pilot = _progress(pilot_db, PILOT)
    assert pilot["P-SDLA"][0] == Decimal("25.5")
    assert pilot["P-SWITCH-SL2"][0] == Decimal("17.0")
    assert not {"T-SDLA", "T-IS2000-SL2"} & pilot.keys()
    eng = make_engine("app_user", pilot_db)
    try:
        with eng.connect() as conn, conn.begin():
            set_org(conn, PILOT)
            assert conn.scalar(text("select count(*) from evidence")) == 12
    finally:
        eng.dispose()


def test_seed_targets_follow_scheme_rules(pilot_db: str) -> None:
    """데모·파일럿 시드의 모든 인증 목표가 지금 스킴 규칙(ADR-016)을 지킨다.

    규칙(scheme_rules.py)을 바꿨는데 시드가 맞지 않으면 여기서 실패한다.
    그때는 시드를 고칠지 사람에게 묻는다(CLAUDE.md 규칙 8).
    """
    from app.services.scheme_rules import Prereq, target_issues

    eng = make_engine(OWNER, pilot_db)  # 소유자 계정: 회사 구분 없이 모든 목표를 본다
    try:
        with eng.connect() as conn:
            rows = conn.execute(
                text(
                    "select t.code, t.scheme, t.standard, t.target_level,"
                    " p.code as pre_code, p.scheme as pre_scheme, p.standard as pre_standard"
                    " from certification_target t"
                    " left join certification_target p on p.id = t.prerequisite_target_id"
                )
            ).all()
    finally:
        eng.dispose()
    by_code = {r.code: r for r in rows}
    assert {"T-SDLA", "T-IS2000-SL2", "P-SDLA", "P-SWITCH-SL2"} <= by_code.keys()
    assert by_code["T-IS2000-SL2"].pre_code == "T-SDLA"
    assert by_code["P-SWITCH-SL2"].pre_code == "P-SDLA"
    for r in rows:
        pre = Prereq(r.pre_code, r.pre_scheme, r.pre_standard) if r.pre_code else None
        assert target_issues(r.scheme, r.standard, r.target_level, pre) == [], r.code
