# ADR-011: PostgreSQL은 Entra 인증 + 비밀번호 인증 유지(LiteLLM 전용 역할 하나)

- 상태(Status): proposed (초안, B1 — 사람 결정 대기)
- 관련 규칙: CLAUDE.md 절대 규칙 2·7, `.claude/rules/infra.md` ("키 인증은 가능한 곳에서 끈다")

## 맥락 (Context)

앱(`app_user` 권한)과 마이그레이션은 관리 ID로 Entra 인증을 쓴다. 그러나 AI 게이트웨이(LiteLLM)의 사용량 로그 DB(`litellm`)는 연결 문자열 비밀번호 방식만 지원하는 것으로 알려져 있다(이 PC에서 확인하지 못함 — 착수 시 LiteLLM 문서 확인 필요).

## 결정 (Decision)

서버 인증을 `activeDirectoryAuth: Enabled` + `passwordAuth: Enabled`로 둔다. 비밀번호 역할은 `litellm_gw`(litellm DB 전용)와 서버 관리자 계정뿐이고, 둘의 비밀번호는 secure 파라미터로 받아 Key Vault에만 저장한다. 앱 ID와 마이그레이션 ID는 비밀번호를 쓰지 않는다. 마이그레이션 ID(`id-migrate-*`)가 Entra 관리자다. Key Vault 읽기 역할은 볼트 전체가 아니라 비밀 단위로 준다(api: ai-gateway-key·auth-signing-key, gateway: litellm-master-key·litellm-database-url, embed: ai-gateway-key, web: 없음). 관리자 비밀번호(`postgres-admin-password`)는 어떤 앱 ID도 읽지 못한다. 근거는 데모 프로필에서 드러난 약점이다(`infra/demo/README.md` 위험 절: 관리 ID 하나가 볼트 전체를 읽어 컨테이너 탈취 시 RLS 우회 자격에 닿음).

## 기각 대안 (Rejected Alternatives)

| 대안 | 기각 사유 | 다시 검토할 조건 |
|---|---|---|
| 비밀번호 인증 완전 차단 | LiteLLM 사용량 로그를 쓸 수 없다(기능 요건 AI-05 관측 약화) | LiteLLM이 Entra 토큰 연결을 지원할 때 |
| 게이트웨이를 DB 없이 운영 | 기능별 모델 호출량·비용 로그 요건(6.1)을 못 채운다 | 사용량 로그를 App Insights로 대체할 때 |
| litellm 전용 별도 DB 서버 | DB 서버 하나의 월 고정비 추가(당시 B2s, ADR-013 이후 범용 D2ads_v5라 더 큼), 파일럿 규모에 과함 | 앱 DB와 완전 분리 요구가 생길 때 |
| 토큰을 주기적으로 갱신하는 사이드카 | 구성 복잡도, 검증 부담 | 위와 같음 |

## 결과 (Consequences)

- 좋아지는 것: 앱 경로는 비밀번호가 없다. 남는 비밀은 Key Vault 한 곳이다.
- 감수하는 것: 비밀번호 인증 표면이 남는다(그래도 PE로 VNet 안에서만 접근).
- 후속 작업: `litellm_gw` 역할·`litellm` DB 소유권 부여를 마이그레이션 Job(B2)이 수행. 앱 ID → `app_user` 연결 방식(역할 멤버십 + `SET ROLE` 또는 같은 이름 역할)은 B3에서 확정.
