# 03_architecture — INDEX

아키텍처 설계서와 ADR. 템플릿: `99_toolchain/03_templates/ADR.md`.

- 아키텍처 그림과 로컬↔Azure 구성: `docs/roadmap.md`(비공개) 4장
- 결정 기록(요약 표): `docs/roadmap.md`(비공개) R1
- (미작성) `final_architecture.md` — 6계층(표현·애플리케이션·오케스트레이션·모델·데이터·운영) × 횡단 관심사(보안·비용·관측·거버넌스)

## ADR 목록 (발표에서 기각 대안을 묻는 결정)

ADR-001~007은 `docs/roadmap.md` R1에 이미 기록된 결정을 2026-11-30에 ADR 형식으로 옮긴 것이다(새 결정 없음). roadmap·명세에 근거가 없는 기각 사유는 각 ADR에 "기록 없음"으로 적었다.

| ADR | 결정 | 기각 대안 | 근거 위치 |
| --- | --- | --- | --- |
| [ADR-001](ADR-001-ai-gateway-aliases.md) (작성됨) | 모델은 AI 게이트웨이(LiteLLM) 별칭으로만 호출 | 앱에서 Ollama 직접 호출 | roadmap 4.3, R10 |
| [ADR-002](ADR-002-self-hosted-models-only.md) (작성됨) | 자체 호스팅 모델(Ollama)만 사용, 외부 모델 API 미사용 | Azure OpenAI, 하이브리드 라우팅 | roadmap 4.3, R1 |
| [ADR-003](ADR-003-container-apps-gpu-vm.md) (작성됨) | Container Apps + GPU VM | AKS, Container Apps 서버리스 GPU(Korea Central 미지원) | roadmap 4.3, R4 |
| [ADR-004](ADR-004-langgraph-coordinator-rule-critic.md) (작성됨) | LangGraph coordinator–서브에이전트 그래프, 규칙 기반 critic | 고정 워크플로, 단일 에이전트 도구 루프, 모델 기반 critic | agent-copilot-spec 6장 |
| [ADR-005](ADR-005-hybrid-search-postgres.md) (작성됨) | 하이브리드 검색을 PostgreSQL(pgvector + pg_trgm + RRF)로 | Azure AI Search, 벡터 단독 | db/schema_search.sql, R10 |
| [ADR-006](ADR-006-org-isolation-rls.md) (작성됨) | 회사 격리는 DB 행 수준 보안, 예외는 `resolve_membership` 하나 | 앱 계층 필터, 회사별 DB | roadmap R1 (M0) |
| [ADR-007](ADR-007-copilot-propose-confirm.md) (작성됨) | 코파일럿 쓰기는 제안 + 사람 확인 | 코파일럿 직접 쓰기 | CLAUDE.md 규칙 4 |
| [ADR-009](ADR-009-worker-tool-loop.md) (작성됨) | 워커는 LangGraph 노드 안의 직접 도구 루프 | LangChain `create_agent` 프리빌트, 그래프 없는 단일 도구 루프 | M8 구현, agent-copilot-spec 6.0 |
| [ADR-008](ADR-008-local-model-profile.md) (작성됨) | 로컬 개발·회귀는 라이트 모델 프로필, 기준 평가는 GPU VM | 폴백 의존 현행 유지, 로컬 3b로 기준 평가, 로컬에 7b 설치 | M6 CPU 실측 |
| [ADR-010](ADR-010-private-endpoint-scope.md) (초안) | private endpoint는 PostgreSQL·Blob·Key Vault, ACR은 공용 + Entra | 서비스 엔드포인트, 공용 + IP 허용, ACR Premium PE | B1 인프라 |
| [ADR-011](ADR-011-postgres-auth-litellm.md) (초안) | PostgreSQL Entra 인증 + LiteLLM 전용 비밀번호 역할 하나 | 비밀번호 완전 차단, 게이트웨이 DB 제거, 별도 DB 서버 | B1 인프라 |
| [ADR-012](ADR-012-ollama-vm-egress-bootstrap.md) (초안) | Ollama VM 2단계 송신 정책(부트스트랩만 NAT, 이후 차단) | 송신 상시 허용, Blob 스테이징, 전용 ACA 환경, Azure Firewall | B1 인프라 |
| [ADR-013](ADR-013-postgres-general-purpose-sku.md) (작성됨) | 관리형 PostgreSQL을 Burstable B2s → 범용 D2ads_v5 | B2s 유지(생성 거절), 메모리 최적화 E2, D2ds_v5, 구세대 v4, 다른 리전, VM 컨테이너, 구독 변경 | B2s `SkuNotAvailable`, 2026-11-30 생성 시험 |
| [ADR-014](ADR-014-standard-model-14b.md) (작성됨) | 표준 구성의 `chat-large`를 qwen2.5:7b → qwen2.5:14b (2026-11-28 모델 구성의 chat-large를 대체) | 7b 유지 + 프롬프트·규칙 조정, 3b 유지, 다른 계열 모델(미평가), 더 큰 모델(T4에 안 들어감), 외부 LLM API | 같은 T4 VM 평가 3b 11·7b 14·14b 17·17(/20), 결정 뒤 S4-03 처리 후 18. 평가 전용 VM + 로컬 스택 측정, 표준 구성 전체는 미배포. `evals/reports/2026-12-01-5`~`-9`(고도화 브랜치 병합과 함께 main에 들어온다) |
| [ADR-015](ADR-015-local-pilot-install.md) (작성됨) | 파일럿 회사 사내 설치판 — 한 대 시연, 목업 데이터, CPU 라이트 프로필, `.env` 값은 사람이 입력 | Azure 데모 환경, 개발용 compose 그대로, 이미지 사전 빌드, 비밀 자동 생성, 코파일럿 제외, 더 작은 모델 | 사람 결정 2026-12-01, 대상 노트북 실측은 설치 뒤 |
| [ADR-016](ADR-016-scheme-rules-cra-class.md) (작성됨) | 인증 스킴 규칙(목표 생성 때 스킴·표준·수준 검사), 제외 근거(해당 없음/범위 축소, ISASecure는 범위 축소 불가), CRA 제품 분류 값 제한·판정 기록, 선행 4-1 목표(C10), 규칙 버전·조회일 | DB CHECK 제약, ISASecure 제외 전면 금지, 경고만, 별도 판정 테이블 | 인증 준비 계획 대조 검토 2026-12-03 |
| [ADR-017](ADR-017-tuvsud-scheme-example2.md) (작성됨) | TÜV SÜD 자체 인증 스킴 값 `TUVSUD_mark`(4-1 ML-2 이상, 4-2·3-3 선행 4-1 필수·스킴 무관, 범위 축소 불가, 안내 값 유효 3년·사후 심사 12개월), ISASecure SDLA 최소 ML 3→2, 예시 2 시드(가상 회사·NS-500) | 기존 `TUV_mark` 규칙 수정, 선행 스킴 강제, 4-2 최소 SL 2, 인증서 테이블 동시 추가, 파일럿 시드 변경 | 사람 결정 2026-12-11, 공식 페이지·인증서 사본 조사 2026-12-11 |
