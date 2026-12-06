# 99_toolchain/03_templates

재사용 템플릿. 복사해서 정해진 SDD 위치에 두고 `<...>`를 채운다. 각 템플릿의 구조는 `01_automation/doc_lint.py`가 검사한다(`tests/test_doc_lint.py`가 템플릿 자체도 검사).

| 템플릿 | 복사 위치 | lint |
|---|---|---|
| `ADR.md` | `sdd/01_planning/03_architecture/ADR-NNN-<topic>.md` | `doc_lint.py adr` |
| `runbook.md` | `sdd/05_operate/01_runbooks/<service>.md` | `doc_lint.py runbook` |
| `verify.md` (3블록 + 회귀 4분면) | `sdd/04_verify/<section>/<feature>_verify.md` | `doc_lint.py verify` |
| `todos.md` (5섹션) | `sdd/02_plan/01_feature/<domain>_todos.md` | `doc_lint.py todos` |
| `ai_impact_assessment.md` | `sdd/04_verify/01_feature/<system>_ai_impact.md` | `doc_lint.py impact` |
| `model_card.md` | `sdd/04_verify/01_feature/<model>_model_card.md` | `doc_lint.py modelcard` |
| `origin_lineage.md` | `sdd/01_planning/04_data/origin_lineage.md` | `doc_lint.py lineage` |
| `data_contract.md` | `sdd/01_planning/04_data/<dataset>_contract.md` | `doc_lint.py datacontract` |

학습자 문서는 `--strict`로 검사한다 → `TODO`, `<...>` 자리표시자가 남아 있으면 FAIL.
