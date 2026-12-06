# 09_security

- 절대 규칙 9개: `CLAUDE.md`(비공개)
- 코파일럿 가드레일: `agent/agent-copilot-spec.md`(비공개) 7장
- 법적·운영 검토: `docs/roadmap.md`(비공개) R7

## 강제 장치 지도 (보장은 코드·DB·설정이, 권고는 문서가)

| 지키려는 것 | 강제 장치(결정적) | 위치 | 상태 |
| --- | --- | --- | --- |
| 회사 간 데이터 격리 | PostgreSQL 행 수준 보안 + 앱 계정 분리 | `db/schema.sql` | 스키마 있음, 테스트 M2 |
| 자기 승인 방지 | DB 트리거 `enforce_no_self_approval` | `db/schema.sql` | 있음 |
| 감사 로그 변조 방지 | 추가 전용 트리거 + 해시 체인 | `db/schema.sql` | 있음 |
| 승인된 증적 변경 방지 | DB 트리거(두 번째 리비전) | `api/migrations/` | M2 |
| 코파일럿 무단 쓰기 방지 | 제안 도구는 `copilot_proposal`만 생성, 반영은 확인 API | `api/app/copilot/` | M7·M9 |
| 근거 없는 수치·보장 표현 | 규칙 기반 critic K-1~K-6 | `api/app/copilot/` | M8 |
| 외부 모델 호출 차단 | 게이트웨이 설정에 없는 모델은 호출 불가 | `ai-gateway/litellm.config.yaml` | 설정 있음 |
| `.env` 노출 방지 | 권한 설정 deny | `.claude/settings.json` | 있음 |
| 비밀 커밋 방지 | 커밋 전 시크릿 스캔 훅 | `.claude/hooks/` | M1 |
| 파괴적 명령 차단 | PreToolUse 훅 | `.claude/hooks/` | M1 |

- [control_mapping.md](control_mapping.md) — 통제 매핑 초안(2026-11-30): 절대 규칙 1~9·OWASP LLM Top 10·개인정보 ↔ 강제 장치 ↔ 검증. 위 표의 "상태" 열은 착수 시점 기준이라 최신 상태는 이 문서를 본다
- AI 영향평가서·model card: [`sdd/04_verify/01_feature/`](../../04_verify/01_feature/README.md)
- (미작성) 6 거버넌스 게이트 점검표
