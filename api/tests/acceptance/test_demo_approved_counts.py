"""인수 시나리오 3의 "승인된 증적 수가 각각 1 늘어난다 / 진척률·갭은 그대로" 두 줄 (AC-EVD-02-4).

기존 test_evidence.py 의 인수 흐름은 CR 1.7 한 건의 수만 본다. 여기서는 feature 문구 그대로
세 요구사항(CR 1.7·CR 1.5·CR 1.11) 모두를 승인 전후로 비교한다. 실제 PostgreSQL, 롤백 격리(공용 DB 불변).
"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

Login = Callable[[str], dict[str, str]]
CODES = ["CR 1.7", "CR 1.5", "CR 1.11"]
TARGET = "T-IS2000-SL2"


def _counts(api: TestClient, h: dict[str, str]) -> dict[str, tuple[int, int]]:
    items = api.get(f"/api/v1/targets/{TARGET}/controls?limit=500", headers=h).json()["items"]
    by = {i["control_code"]: i for i in items}
    return {c: (by[c]["linked_evidence_count"], by[c]["approved_evidence_count"]) for c in CODES}


@pytest.mark.ac("AC-EVD-02-4")
def test_approval_raises_approved_count_of_each_linked_requirement_but_not_progress(
    api: TestClient, login: Login
) -> None:
    editor, admin = login("dev@demo.example"), login("security@demo.example")
    before = _counts(api, admin)
    head = api.get(f"/api/v1/targets/{TARGET}/progress", headers=admin).json()
    assert (head["progress_pct"], head["gap_count"]) == (20.8, 42)

    res = api.post(
        "/api/v1/evidence",
        headers=editor,
        data={"title": "IS-2000 비밀번호 정책 검증 보고서", "type": "test_report"},
        files={"file": ("report.pdf", b"%PDF-1.4 acceptance counts\n", "application/pdf")},
    )
    assert res.status_code == 201, res.text
    code, vid = res.json()["evidence_code"], res.json()["versions"][0]["version_id"]
    link = api.post(
        f"/api/v1/evidence/{code}/links",
        headers=editor,
        json={"target": TARGET, "control_codes": CODES},
    )
    assert link.status_code == 201, link.text
    review = f"/api/v1/evidence-versions/{vid}/review"
    assert api.post(review, headers=editor, json={"action": "submit"}).status_code == 200

    # 연결·제출만으로는 연결 수만 늘고 승인된 증적 수는 그대로
    mid = _counts(api, admin)
    for c in CODES:
        assert mid[c] == (before[c][0] + 1, before[c][1]), c

    assert api.post(review, headers=admin, json={"action": "approve"}).status_code == 200
    after = _counts(api, admin)
    for c in CODES:
        assert after[c] == (before[c][0] + 1, before[c][1] + 1), (
            c
        )  # 승인된 증적 수가 각각 1 늘어난다

    done = api.get(f"/api/v1/targets/{TARGET}/progress", headers=admin).json()
    assert (done["progress_pct"], done["gap_count"]) == (20.8, 42)  # 증적 승인만으로는 그대로
