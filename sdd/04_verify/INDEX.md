# 04_verify — INDEX

검증 기록: verify 3블록(Status · Retained Checks · Residual Risk) + 회귀 4분면. 템플릿: `99_toolchain/03_templates/verify.md`.

- [01_feature/](01_feature/README.md) — 기능별 검증, AI 영향평가서, model card
- [01_feature/cert_tracker_ai_impact.md](01_feature/cert_tracker_ai_impact.md) — AI 영향평가서(초안) · [01_feature/copilot_models_model_card.md](01_feature/copilot_models_model_card.md) — model card(초안)
- [01_feature/m12_acceptance_verify.md](01_feature/m12_acceptance_verify.md) — M12 로컬 데모 인수(시나리오 ↔ AC ↔ 테스트 대응표, 실행 결과, 회귀 4분면, 미달 항목). 결과: partial
- [01_feature/m12_acceptance_7b_verify.md](01_feature/m12_acceptance_7b_verify.md) — M12 인수 표준 구성(7b) 재실행: 첫 실행 11/12(대체 S6 테스트 격리 문제) → 수정 후 12/12 통과, 실제 모델 S6 통과. S8은 범위 밖
- [01_feature/m12_acceptance_14b_verify.md](01_feature/m12_acceptance_14b_verify.md) — M12 인수 표준 구성(14b, 2026-12-01 ADR-014 채택): 실험 구성 첫 실행·표준 최종 실행 모두 12/12, 캡처 6장(카드 포함)·데모 영상 재녹화·mp4 교체(3분 24초). AC-DEV-02-1 닫힘(평가 18/20·6/6·26/26, 관리형 DB·Entra 미배포 한계)
- [01_feature/m12_acceptance_verify.md](01_feature/m12_acceptance_verify.md) 끝의 "ADR-016 변경 영향 점검" — PR #51이 인수 spec·AC 추적에 준 영향(2026-12-03)
- (미작성) `harness_verify.md` — 하네스(에이전트·훅·contract) 검증. M1에서 `lab.sh`·`contract.json`·훅이 들어온 뒤 작성

결과 숫자는 손으로 적지 않는다. 명령과 산출물 경로(`tmp/proof-results.json`, `evals/reports/`)를 적는다.
