# 99_toolchain/01_automation

검증을 코드로. 사람이 "봤다"가 아니라 게이트가 "통과시켰다"를 완료 기준으로 삼는다.

| 스크립트 | 역할 | 사용처 |
|---|---|---|
| `doc_lint.py` | ADR·verify·runbook·todos·lineage·impact·modelcard·datacontract 구조 검사, EARS lint, 비기능 수치 항목 수 검사 | 차시 게이트 전반 |
| `secret_scan.py` | 시크릿 의심 문자열 탐지(값은 출력하지 않음) | `pre_commit_secret_scan.py` 훅, w3-1 S2 |

모든 스크립트: Python 표준 라이브러리만 사용, 출력은 ASCII, exit 0 = PASS / 1 = FAIL.
