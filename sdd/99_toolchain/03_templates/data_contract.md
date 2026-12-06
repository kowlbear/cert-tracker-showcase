# Data Contract: <dataset/table>

> 생산자와 소비자 사이의 약속. 위반은 품질 게이트(`data_gate.py`)가 exit 1로 막는다.

## Owner
- 생산자: <팀/서비스> · 소비자: <팀/서비스> · 변경 승인: <role>

## Schema
| 필드 | 타입 | nullable | 설명 | 예시 |
|---|---|---|---|---|
| <deal_amount_won> | integer | no | 거래금액(원) | 825000000 |

## Quality Rules
- <필수 필드 결측 0%>
- <금액 > 0>
- <자연키 중복 0건>

## Freshness / SLA
- 적재 주기: <일 1회 06:00 KST> · 지연 허용: <2시간>

## Personal Data
- PII 포함 여부: <없음/있음 → 처리 방식>

## Change Policy
- 스키마 진화: <추가는 하위호환, 삭제·타입 변경은 버전업 + 공지 N일 전>
