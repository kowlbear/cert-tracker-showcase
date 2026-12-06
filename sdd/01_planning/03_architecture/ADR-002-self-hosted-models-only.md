# ADR-002: 자체 호스팅 모델(Ollama)만 쓰고 외부 모델 API는 쓰지 않는다

- 상태(Status): accepted (2026-11-28, `docs/roadmap.md` R1의 결정을 사후에 ADR 형식으로 옮김)
- 결정자: kowlbear(프로젝트 소유자) · 리뷰어: 이 문서는 PR #30의 spec-reviewer 판정(구현 검토는 M6 PR)
- 관련 AC: AC-AI-00-1 · 백로그: AI-00, AI-04 · 관련 요구: `docs/roadmap.md` 4.3·10장·R1·R3·R7, `CLAUDE.md` 절대 규칙 1, `sdd/01_planning/m0_orientation.md` 5장

## 맥락 (Context)

이 앱이 모델에 보내는 것은 회사의 인증 준비 현황(진척·갭·증적 제목과 설명·승인 이력)이다. 제품 보안 준비 상태가 드러나는 자료라 민감도가 높다. 리전은 Korea Central로 정했고(`docs/roadmap.md` R3), 비기능 요구는 "업무 데이터·파일·코파일럿 대화·모델 추론까지 모두 Korea Central"이다(10장).

같은 팀의 리테일 챗봇 이전 설계는 Azure에서 Azure OpenAI로 바꾸는 안이었다(R10).

## 결정 (Decision)

보안 민감도 때문에 외부 모델 API(OpenAI, Anthropic, Azure OpenAI 등)와 Ollama `*-cloud` 모델을 쓰지 않고, 로컬과 Azure 모두 Ollama로 자체 호스팅한 모델만 쓴다.

모델 구성은 리테일 챗봇 설계와 같다: `chat-small` = qwen2.5:3b, `chat-large` = qwen2.5:7b, `embed` = bge-m3(1024차원). qwen2.5:3b는 비상업 라이선스이며, 현재 사용 범위(사내 개발·평가·파일럿)에서는 그대로 쓰고 다른 회사가 쓰는 서비스로 넓히기 전에 `chat-small`을 바꾼다(2026-11-28 결정, `docs/roadmap.md` 4.3·R7).

## 근거 (Rationale)

- 보안·데이터 위치: 모델 추론까지 회사가 통제하는 환경(개발자 PC, Korea Central 사설망의 VM) 안에서 끝난다. 개인정보 국외 이전 문제가 생기지 않는다(R3).
- 점검 가능성: 게이트웨이 설정에 없는 모델은 호출할 수 없다(ADR-001). 설정 파일 두 개가 Ollama 공급자만 쓰는지를 테스트가 확인한다(`api/tests/copilot/test_gateway_config.py`의 `test_only_ollama_no_cloud_or_external_provider`).
- 일관성: 로컬과 Azure가 같은 모델 태그를 쓴다(4.1 원칙).
- 기록 없음: 외부 API 대비 비용 비교는 저장소에 없다.

## 기각 대안 (Rejected Alternatives)

| 대안 | 기각 사유 | 다시 검토할 조건 |
|---|---|---|
| A. Azure OpenAI(리테일 챗봇 이전 설계) | 보안 요구로 Azure에서도 Ollama를 유지한다(R10 "미적용"). 참고: R4는 Foundry 모델의 지역 배포 제한을 점검했지만 Ollama 결정 뒤 "해당 없음"으로 기록했다(기각의 이유가 아니라 결과다) | 재검토 조건의 기록 없음 — 사람 확인 필요 |
| B. 하이브리드 라우팅(민감하지 않은 질문만 외부 API) | INDEX에 기각 대안으로 적혀 있으나 기각 사유의 기록은 roadmap에 없다 | 기록 없음 |
| C. v5 계획의 다른 로컬 모델 후보(qwen3·gpt-oss) 비교 | 리테일 챗봇과 같은 구성으로 대체했다(R1 2026-11-28). 검증된 구성을 재사용한다 | 평가 미달이 계속될 때 — `chat-large`만 상향(R5 B-3) |
| D. EXAONE 등 비상업 모델 추가 | 비상업 라이선스 모델은 제외한다(R7). qwen2.5:3b는 현재 범위에 한해 예외로 유지 | 없음 |

## 결과 (Consequences)

- 좋아지는 것: 회사 데이터가 외부 모델 사업자에게 가지 않는다. 사람 정보를 토큰으로만 보내는 규칙(절대 규칙 5)은 최소 권한 원칙으로 그대로 유지한다.
- 감수하는 것(오늘까지 드러난 것):
  - 품질: 로컬 라이트 프로필(워커도 3b)의 평가는 기준 판정에서 시나리오 14/20(기준 16), 가드레일 6/6, 라우팅 26/26이다(`evals/reports/2026-11-30-8.md`). 공식 실행 네 번의 시나리오 수는 15·14·15·14였다(`docs/progress.md` G3). 표준 구성(7b)은 아직 평가하지 못했다.
  - 운영: GPU가 필요하다. 이 구독의 T4 GPU 할당량이 0이어서 Azure 데모는 CPU VM과 라이트 프로필로 했다(ADR-003).
  - 라이선스: `chat-small`의 모델이 비상업 라이선스라 외부 회사에 서비스하기 전에 교체해야 한다. 게이트웨이 설정 한 줄이라고 기록돼 있으나 교체 후 평가는 다시 해야 한다.
- 후속 작업: Phase 1b에서 표준 구성 평가, VM 송신 차단과 모델 다이제스트 고정(ADR-012 초안), 외부 서비스 전 `chat-small` 교체.

## 갱신 메모 (2026-12-01)

본문의 모델 구성 중 `chat-large` = qwen2.5:7b는 2026-12-01 [ADR-014](ADR-014-standard-model-14b.md)로 qwen2.5:14b가 됐다. "표준 구성(7b)은 아직 평가하지 못했다"는 작성 시점의 사실이고, 이후 평가 결과(7b 14/20, 14b 17/20)는 ADR-014에 있다. 자체 호스팅만 쓴다는 결정과 `chat-small` 3b의 비상업 라이선스 위험은 그대로다. 본문은 기록이라 고치지 않았다.

> 규칙: 결정은 사람이 내린다. Claude는 대안 탐색(plan mode)과 초안을 돕는다. 파일명에 날짜·버전 접미사 금지(Final-Only Rule) — 바뀌면 새 ADR로 supersede.
