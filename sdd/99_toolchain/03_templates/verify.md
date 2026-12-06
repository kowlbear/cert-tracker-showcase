# Verify: <feature>

> 위치: `sdd/04_verify/<section>/<feature>_verify.md` · current-state overwrite · 원본 증거는 Evidence Sidecar(`tmp/…-runs/`)에 누적

## Status
- 결과: pass | fail | partial
- 근거 명령: `<예: python proof/run_proof.py>` → `<artifact 경로>`
- 검증 환경: <local | DEV | PROD>

## Retained Checks
| suite | runner | 대상 AC | artifact |
|---|---|---|---|
| <tests/test_x.py> | <minitest/pytest> | <AC-1, AC-2> | <tmp/proof-results.json> |

### Regression Scope (회귀 4분면)
| 분면 | 대상 | 확인 방법 |
|---|---|---|
| direct | <수정한 파일·모듈> | <테스트> |
| upstream | <의존하는 상위> | <테스트> |
| downstream | <결과를 받는 하위> | <테스트> |
| shared | <공통 계약·스키마·공유 모듈 — 가장 자주 누락> | <테스트> |

## Residual Risk
- <통과했어도 남는 위험 1 — 무엇이 검증되지 않았고 왜>
- <위험 2 — 완화 계획/담당>
