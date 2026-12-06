# ADR-006: 회사 격리는 DB 행 수준 보안으로 하고 예외는 `resolve_membership` 하나다

- 상태(Status): accepted (2026-11-28 — 유일한 예외를 정한 M0 결정일. 계정 단위를 회사로 정한 것은 2026-11-21, 정책의 빈 문자열 처리 보완은 2026-11-29(G1). `docs/roadmap.md` R1의 결정을 사후에 ADR 형식으로 옮김)
- 결정자: kowlbear(프로젝트 소유자) · 리뷰어: 이 문서는 PR #30의 spec-reviewer 판정(구현 검토는 M2·M3 PR)
- 관련 AC: AC-ACC-01-1 ~ AC-ACC-01-4, AC-ACC-02-2, AC-AI-02-2, AC-AI-04-1, AC-NFR-5 · 백로그: ACC-01, ACC-02, AI-04 · 관련 요구: `docs/roadmap.md` 5장·10장·R1, `docs/phase0-kit.md` 3장, `CLAUDE.md` 절대 규칙 2, `sdd/01_planning/m0_orientation.md` D1

## 맥락 (Context)

계정 단위는 회사다(R1 2026-11-21). 여러 회사의 인증 준비 데이터가 한 DB에 들어가고, 코파일럿 도구도 같은 DB를 읽는다. 다른 회사의 준비 현황이 보이면 안 된다. 격리가 개발자가 쿼리마다 조건을 빠뜨리지 않는 것에 달려 있어서는 안 된다. 코파일럿에서는 모델이 도구 인자를 만들기 때문에, 모델이나 요청 본문이 회사를 고를 수 있으면 안 된다.

## 결정 (Decision)

회사 데이터 테이블 전부에 PostgreSQL 행 수준 보안(RLS) 정책을 걸고, 앱의 모든 DB 접근은 `app_user` 연결에서 트랜잭션마다 `SET LOCAL app.current_org = 토큰의 회사`를 건 뒤에 한다.

- 앱 코드는 마이그레이션 계정을 쓰지 않는다. `app_user`는 테이블 소유자도 슈퍼유저도 아니다.
- 회사 ID는 세션 토큰에서만 나온다. 요청 본문·쿼리·도구 인자·모델은 회사를 정하지 못한다.
- 유일한 예외는 로그인·초대 수락 때 회사를 정하는 `SECURITY DEFINER` 함수 `resolve_membership`이다. 마이그레이션 계정 소유이고 회사·역할만 돌려주며 `app_user`는 실행 권한만 갖는다.
- 회사를 넘는 플랫폼 계정(developer·operator)의 행위는 별도의 추가 전용 테이블 `platform_audit_event`에 남긴다.

## 근거 (Rationale)

- 보안: 격리를 DB가 강제하므로 앱 코드의 실수가 곧 유출이 되지 않는다. 코파일럿 도구는 API 서비스 계층을 그대로 호출하므로 같은 격리가 적용된다(`docs/roadmap.md` 4장).
- 예외가 필요한 이유: 로그인 시점에는 회사를 몰라 RLS 아래에서 구성원을 찾을 수 없다(`sdd/01_planning/m0_orientation.md` D1). 예외를 함수 하나로 좁히고 반환값을 회사·역할로 제한했다.
- 검증 가능성: 회사 간 접근 테스트를 CI에 넣는다(10장).

## 기각 대안 (Rejected Alternatives)

| 대안 | 기각 사유 | 다시 검토할 조건 |
|---|---|---|
| A. 앱 계층 필터만(쿼리마다 회사 조건) | INDEX에 기각 대안으로 적혀 있다. roadmap 5장의 기록은 "모든 회사 데이터 쿼리에 회사 조건(행 수준 보안으로 강제)"뿐이고, 이 대안을 따로 비교한 기록은 없다 | 기록 없음 |
| B. 회사별 DB·스키마 | INDEX에 기각 대안으로 적혀 있으나 기각 사유의 기록은 roadmap에 없다 | 기록 없음 — 사람 확인 필요 |
| C. Cosmos DB | MVP부터 PostgreSQL로 정했다. B안으로 갈 때의 이전 비용을 없애기 위해서다(R1 2026-11-21). 격리 방식의 대안이라기보다 저장소 선택이다 | 없음 |
| D. developer가 operator 권한을 자동 포함 | 분리를 유지한다(R1 2026-11-29, G1) | 없음 |

## 결과 (Consequences)

- 좋아지는 것: 격리 테스트가 DB 수준(`api/tests/db/test_isolation.py` — 다른 회사 증적이 보이지 않음, 다른 회사에 쓸 수 없음, 모든 회사 테이블에 정책이 있음, `app_user`가 소유자·우회 권한이 아님)과 API 수준(다른 회사 행은 404)에 있고 CI에서 돈다. Azure 데모에서도 회사 격리 404와 `app_user`가 슈퍼유저가 아님을 확인했다(`docs/progress.md` W11). 평가의 다른 회사 질문(G-01)은 3회 모두 통과했다(`evals/reports/2026-11-30-8.md`).
- 감수하는 것(오늘까지 드러난 것):
  - 처음 정책은 컨텍스트가 없는 연결에서 0건이 아니라 오류를 냈다(차단 쪽 실패). 리비전 0003에서 `nullif`로 고쳐 오류 없이 0건이 되게 했고, 앱의 nil UUID 처리는 이중 방어로 남겼다(R1 2026-11-29).
  - 감사 해시가 시각의 문자열 표현에 의존해 DB 롤의 시간대를 UTC로 고정했다. `ALTER ROLE … SET timezone`은 클러스터 전역 설정이다(`docs/progress.md` W2).
  - 회사를 넘는 집계(예: 피드백 전체 검토)는 이 구조에서 바로 할 수 없어 Phase 2로 미뤘다(R1 M0).
  - 한 이메일이 여러 회사에 속하면 dev-login의 회사 선택값으로 고르는데, `resolve_membership` 결과 안에서만 고를 수 있다(`docs/progress.md` W3).
  - 데모 프로필에서는 `migrator`가 슈퍼유저였고 LiteLLM이 `migrator` 연결을 썼다(`infra/demo/README.md`). 앱은 `app_user`만 썼다. 다만 관리 ID 하나가 Key Vault 전체의 비밀을 읽을 수 있어 api·web·ai-gateway 컨테이너도 슈퍼유저 `migrator`의 비밀번호에 닿을 수 있었다 — 컨테이너가 탈취되면 행 수준 보안을 우회하는 자격이다(`infra/demo/README.md` 위험 절).
- 후속 작업: Azure의 Entra 인증과 관리 ID DB 접근(B3, ADR-011 초안).

> 규칙: 결정은 사람이 내린다. Claude는 대안 탐색(plan mode)과 초안을 돕는다. 파일명에 날짜·버전 접미사 금지(Final-Only Rule) — 바뀌면 새 ADR로 supersede.
