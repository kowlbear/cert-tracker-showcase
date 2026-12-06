# SDD 정본 — 색인

이 저장소의 명세·계획·검증·운영 문서 진입점이다. 구조는 과정 레퍼런스 프로젝트(`adv-lab/ref-project`)를 따른다.
기존 문서(`docs/`, `agent/`, `db/`)는 옮기지 않고 여기서 링크한다(roadmap R1, 2026-11-28). 새 문서(ADR·영향평가서·런북·검증)는 `sdd/` 안에 직접 쓴다.

| 단계 | 폴더 | 내용 |
| --- | --- | --- |
| 원문 | [00_sources/](00_sources/INDEX.md) | 요구 원문. 손대지 않는다 |
| 명세 | [01_planning/](01_planning/INDEX.md) | 기능(EARS AC)·화면·아키텍처·데이터·API·IaC·연계·비기능·보안·테스트 |
| 계획 | 02_plan/(비공개) | 백로그 ID ↔ T번호 ↔ 웨이브 |
| 구현 상태 | [03_build/](03_build/INDEX.md) | 지금의 구현 상태(로그가 아님) |
| 검증 | [04_verify/](04_verify/INDEX.md) | Status · Retained Checks(회귀 4분면) · Residual Risk, 영향평가서 |
| 운영 | [05_operate/](05_operate/INDEX.md) | 런북, delivery status |
| 도구 | [99_toolchain/](99_toolchain/INDEX.md) | 게이트 스크립트, 정책, 템플릿 |

## 포트폴리오 패키지 8종의 위치

| # | 구성 | 위치 | 상태 |
| --- | --- | --- | --- |
| 1 | README | [`README.md`](../README.md) | 있음 (M12, 2026-11-30 수치 갱신) |
| 2 | SDD 정본 | `sdd/` | 기능 명세(EARS AC)·ADR-001~009·ADR-010~012(초안)·M12 검증 문서. 최종 아키텍처 문서는 미작성 |
| 3 | 소스·인프라·하네스 | `api/`, `web/`, `infra/`, `.claude/`, `.mcp.json`, `.agentic-dev/contract.json` | 소스·하네스 있음. 인프라는 표준 설계 초안(미배포)과 데모 프로필 |
| 4 | 평가 리포트 | [`evals/`](../evals/README.md) | 로컬 프로필 공식 리포트 8건(2026-11-30, 시나리오 기준 미달). 표준 구성 모델(chat-large 14b)은 17/20, S4-03 처리 뒤 18/20으로 기준 충족(2026-12-01, [ADR-014](01_planning/03_architecture/ADR-014-standard-model-14b.md) — 리포트는 고도화 브랜치 병합과 함께 main에 들어온다). 평가 전용 T4 VM + 로컬 스택에서 측정(표준 구성 전체 — 관리형 DB·Entra·private endpoint — 는 미배포), 남은 실패 항목 있음 — 한계는 ADR-014 결과 절 |
| 5 | 운영 증빙 | `sdd/05_operate/`, [`portfolio/captures/`](../portfolio/captures/) | Azure 데모 프로필 실행 기록(스케일·롤백·요청 ID 추적, 명령 출력). 포털 화면 캡처와 런북은 없음 |
| 6 | 거버넌스 | [AI 영향평가서](04_verify/01_feature/cert_tracker_ai_impact.md), [model card](04_verify/01_feature/copilot_models_model_card.md), [통제 매핑](01_planning/09_security/control_mapping.md), [ADR-001~012](01_planning/03_architecture/INDEX.md) | 초안(2026-11-30) — "사람 확인 필요" 항목이 남아 있다. 6 거버넌스 게이트 점검표는 미작성 |
| 7 | 데모 영상 | [`portfolio/demo.md`](../portfolio/demo.md) | 있음 (2분 30초, 음성 없음) |
| 8 | 개인 기여 기술서·회고 | `portfolio/contrib/`(비공개) | 진행하며 갱신 |
