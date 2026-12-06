# Policy: regression verification (회귀 4분면)

모든 변경은 `sdd/04_verify`의 verify 문서에 네 분면을 기록한다.

| 분면 | 의미 | 예 |
|---|---|---|
| direct | 수정한 파일·모듈 | `nl2sql/validate.py` |
| upstream | 수정 대상이 의존하는 것 | DB 스키마, 카탈로그 |
| downstream | 수정 결과를 받는 것 | 챗봇 `query_transactions` 툴 |
| shared | 공통 계약·스키마·공유 모듈 | `common/deal_amount.py`, 인덱스(다른 쿼리 계획 변화) |

- shared 분면이 가장 자주 누락된다. 공유 모듈·계약을 건드리면 범위를 넓힌다.
- PROD에서는 DEV보다 회귀 범위를 줄이지 않는다.
- 통과해도 남는 위험은 Residual Risk에 적는다.
