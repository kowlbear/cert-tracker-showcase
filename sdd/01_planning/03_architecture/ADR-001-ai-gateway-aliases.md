# ADR-001: 모델 호출은 AI 게이트웨이(LiteLLM) 별칭으로만 한다

- 상태(Status): accepted (2026-11-28, `docs/roadmap.md` R1의 결정을 사후에 ADR 형식으로 옮김)
- 결정자: kowlbear(프로젝트 소유자) · 리뷰어: 이 문서는 PR #30의 spec-reviewer 판정(구현 검토는 M6 PR)
- 관련 AC: AC-AI-00-1, AC-AI-00-2, AC-AI-00-3 · 백로그: AI-00 · 관련 요구: `docs/roadmap.md` 4장·4.3·R1·R10, `CLAUDE.md` 절대 규칙 1

## 맥락 (Context)

코파일럿은 모델 세 종류를 쓴다(라우터 분류, 워커 답변, 검색 임베딩). 로컬 개발 PC와 Azure는 모델 서버 주소가 다르고, 로컬과 표준 구성은 워커 모델도 다르다(ADR-008). 모델 이름·주소·재시도·타임아웃이 앱 코드에 흩어지면 환경마다 코드가 갈라지고, 어떤 답변이 어떤 모델 호출에서 나왔는지 추적할 곳도 없어진다.

같은 팀의 리테일 챗봇 설계(ADR-001)가 이미 LiteLLM 게이트웨이와 별칭 방식을 쓰고 있었고, 이 앱에 적용할지를 `docs/roadmap.md` R10에서 검토했다.

## 결정 (Decision)

앱 코드는 AI 게이트웨이의 별칭 `chat-small`·`chat-large`·`embed`만 알고, 모델 이름·Ollama 주소·재시도·폴백·타임아웃은 게이트웨이 설정 파일(`ai-gateway/litellm.config.yaml`, 로컬은 `ai-gateway/litellm.local.yaml`)에만 둔다.

세부(모두 `docs/roadmap.md` 4.3의 기록):

- 폴백은 `chat-large → chat-small` 하나이고 첫 토큰 전 실패에만 의미가 있다. `embed`는 폴백하지 않는다(벡터 공간이 달라진다).
- 재시도는 게이트웨이에서 1회, 앱 클라이언트는 `max_retries=0`이다.
- 게이트웨이는 사용량(토큰·지연)을 앱 DB와 분리된 `litellm` DB에 남기고, 앱이 넘긴 `X-Request-Id`를 메타데이터로 기록한다.
- 게이트웨이 마스터 키는 게이트웨이에만 두고 api는 가상 키를 쓴다(설계 기록).

## 근거 (Rationale)

- 운영: 모델 교체·폴백·타임아웃을 설정 파일 한 곳에서 바꾼다. 앱 코드와 이미지는 로컬과 Azure에서 같다(`docs/roadmap.md` 4.1 "같은 이미지·같은 설정 파일, `OLLAMA_BASE_URL`만 변경").
- 보안: 설정에 없는 모델은 호출할 수 없다. 외부 모델 API를 쓰지 않는다는 결정(ADR-002)을 설정 파일 하나로 점검할 수 있다.
- 관측·비용: 답변 한 건과 모델 호출을 같은 요청 ID로 잇는다.
- 재사용: 리테일 챗봇에서 이미 쓰던 방식이라 새로 검증할 것이 적다(R10 "적용").

## 기각 대안 (Rejected Alternatives)

| 대안 | 기각 사유 | 다시 검토할 조건 |
|---|---|---|
| A. 앱에서 Ollama를 직접 호출 | 모델 이름·주소가 코드에 들어가고 폴백·재시도·사용량 기록을 앱이 직접 구현해야 한다. `docs/roadmap.md` R5 B-6에는 이 방식이 게이트웨이 장애 때의 예비안으로만 적혀 있고 "폴백·사용량 로그는 잃음"이라고 기록돼 있다 | LiteLLM 게이트웨이에 장애·호환 문제가 생길 때(B-6). 앱이 OpenAI 호환 클라이언트를 쓰므로 `AI_GATEWAY_URL`만 바꾸면 된다 |
| B. 사용자 요청용 관문까지 별도 게이트웨이(리테일 챗봇의 Spring Cloud Gateway)로 | API 서비스가 하나라 과하다. 인증·요청 ID·회사 컨텍스트는 FastAPI 미들웨어로 처리한다(R10 "미적용") | 서비스가 여럿으로 늘 때 |

## 결과 (Consequences)

- 좋아지는 것: 로컬 라이트 프로필과 표준 구성의 차이가 설정 파일의 두 곳(`chat-large` 모델, `num_ctx`)뿐이고 테스트가 이를 고정한다(`api/tests/copilot/test_gateway_config.py`). 별칭 3종의 호출이 사용량 로그에 호출한 별칭과 같은 요청 ID로 남는 것을 로컬(`./lab.sh verify-gateway`)에서 확인했다. Azure 데모에서는 별칭 3종의 스모크 호출이 통과했고, 요청 ID로 이어진 것을 확인한 사용량 로그는 `chat-large` 1건이다(Log Analytics, `portfolio/captures/azure-ops-2026-11-30.txt`)(`docs/progress.md` W4·W11).
- 감수하는 것: 게이트웨이가 단일 경유점이라 게이트웨이가 죽으면 코파일럿 전체가 멈춘다. 게이트웨이용 `litellm` DB와 키 관리가 따로 필요하다(ADR-011 초안). 데모 프로필과 로컬 compose에서는 api의 게이트웨이 키가 마스터 키와 같은 값이다(`infra/demo/README.md`) — 가상 키 분리는 아직 하지 않았다.
- 확인하지 못한 것: 게이트웨이가 `temperature`·`seed`를 모델 서버에 그대로 넘기는지는 요청 본문 로그가 없어 직접 보지 못했다(`docs/progress.md` W7). 같은 `temperature`·`seed`에서도 출력이 달라지는 원인은 미확인이다(`docs/progress.md` 모델 고도화 1·2회차).
- 후속 작업: Phase 1b에서 api 전용 가상 키 발급, 게이트웨이 DB 인증(ADR-011).

> 규칙: 결정은 사람이 내린다. Claude는 대안 탐색(plan mode)과 초안을 돕는다. 파일명에 날짜·버전 접미사 금지(Final-Only Rule) — 바뀌면 새 ADR로 supersede.
