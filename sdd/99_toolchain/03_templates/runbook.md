# Runbook: <service>

> 위치: `sdd/05_operate/01_runbooks/<service>.md` · current-state overwrite (실제 배포가 있을 때만 갱신)

## Delivery State
| 환경 | 이미지 태그 / 모델 버전 | 배포 시각(UTC) | 배포자 | 검증 결과 |
|---|---|---|---|---|
| DEV | <tag> | <time> | <who> | <proof/verify_dev 결과 링크> |
| PROD | <tag> | <time> | <who> | <결과 링크> |

## Deployment Procedure
1. main merge → GitHub Action 트리거 (`main-push-before-dev-deploy` 정책)
2. DEV 빌드·배포 → `verify_dev` 실행 (contract.json)
3. DEV 통과 시 PROD 승인 요청 (승인자: <role>) — 승인 기록이 감사 추적
4. PROD 배포 → DEV와 **동일한** 검증 재실행 (회귀 범위 축소 금지)

## Rollback
- Trigger: <예: 에러율 > 1% 5분 지속, p95 > SLO 10분 지속>
- 절차: <예: 슬롯 스왑 되돌리기 / `kubectl rollout undo deploy/<name>` / 직전 태그로 `kubectl set image`>
- 롤백 후: 스모크 재실행 → Delivery State 갱신 → 원인 이슈 생성

## Monitoring Baseline
| 지표 | 기준 | 알림 | 대시보드 |
|---|---|---|---|
| p95 latency | <예: < 3s> | <채널> | <링크> |
| error rate | <예: < 1%> | <채널> | <링크> |
| token cost / day | <예: < 예산/30> | <채널> | <링크> |
