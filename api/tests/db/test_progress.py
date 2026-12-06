"""기준 수치(phase0-kit 5장): 진척 집계와 14일 기한. 평가 기준이라 값을 바꾸지 않는다."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import Connection, text

from tests.db.conftest import DEMO, OTHER, set_org


@pytest.mark.ac("AC-TRK-04-1")
@pytest.mark.ac("AC-DEV-02-2")
def test_v_target_progress_baseline(app: Connection) -> None:
    set_org(app, DEMO)
    rows = {
        r.target_code: r
        for r in app.execute(
            text("select target_code, total, done, progress_pct, gap_count from v_target_progress")
        )
    }
    assert rows["T-SDLA"].progress_pct == Decimal("38.3")
    assert (rows["T-SDLA"].done, rows["T-SDLA"].total, rows["T-SDLA"].gap_count) == (18, 47, 29)
    assert rows["T-IS2000-SL2"].progress_pct == Decimal("20.8")
    assert (rows["T-IS2000-SL2"].done, rows["T-IS2000-SL2"].total) == (11, 53)
    assert rows["T-IS2000-SL2"].gap_count == 42
    assert "T-OTHER" not in rows  # 타사 목표는 보이지 않는다


@pytest.mark.ac("AC-TRK-04-1")
def test_other_org_target_zero_progress(app: Connection) -> None:
    set_org(app, OTHER)
    row = app.execute(text("select progress_pct, gap_count, total from v_target_progress")).one()
    assert row.progress_pct == Decimal("0.0")
    assert (row.total, row.gap_count) == (54, 54)


def test_due_within_14_days_from_fixed_base_date(app: Connection) -> None:
    """'오늘'은 파라미터로 전달한다(CURRENT_DATE 금지, C8)."""
    set_org(app, DEMO)
    rows = app.execute(
        text(
            """
            select c.code, tc.due_date
              from target_control tc join control c on c.id = tc.control_id
             where tc.applicable and tc.status <> 'done'
               and tc.due_date between :today and :today + 14
             order by tc.due_date, c.code
            """
        ),
        {"today": date(2026, 12, 10)},
    ).all()
    assert {(r.code, r.due_date) for r in rows} == {
        ("SVV-3", date(2026, 12, 18)),
        ("CR 1.7", date(2026, 12, 20)),
        ("SVV-4", date(2026, 12, 20)),
        ("SM-6", date(2026, 12, 24)),
    }
