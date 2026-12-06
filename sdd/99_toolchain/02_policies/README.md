# 99_toolchain/02_policies

정책 정본. `CLAUDE.md`는 요약만 갖고, 원문은 여기 하나만 둔다.

| 정책 | 요지 |
|---|---|
| `main-push-before-dev-deploy.md` | main push → DEV 배포 → DEV 검증. 선배포 금지 |
| `regression-verification-policy.md` | 회귀 4분면(direct·upstream·downstream·shared)을 04_verify에 기록 |
| `final-only-rule.md` | 날짜·버전 사본 금지, current-state overwrite, Evidence Sidecar |
