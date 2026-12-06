# 10_test

- 인수 시나리오: [`tests/demo_scenario.feature`](../../../tests/demo_scenario.feature)
- 코파일럿 평가 세트 26건(고정): `agent/eval_set.jsonl`(비공개), 채점 방식은 `agent/agent-copilot-spec.md`(비공개) 8장
- DB 기준 수치: `docs/phase0-kit.md`(비공개) 5장
- 테스트 격리: 테스트마다 트랜잭션 롤백 또는 테스트 DB 복제. 평가는 항상 깨끗한 시드에서
- (미작성) AC ↔ 테스트 추적표 — `cert_tracker_feature_spec.md`와 함께 작성
