# ADR-003: 컴퓨트는 Container Apps, 모델은 사설망의 GPU VM에 둔다

- 상태(Status): accepted (2026-11-28, `docs/roadmap.md` R1의 결정을 사후에 ADR 형식으로 옮김. 표준 설계는 아직 배포하지 않았다)
- 결정자: kowlbear(프로젝트 소유자) · 리뷰어: 이 문서는 PR #30의 spec-reviewer 판정(구현 검토는 B1 PR)
- 관련 AC: AC-DEV-03-1, AC-DEV-03-2 · 백로그: DEV-03 · 관련 요구: `docs/roadmap.md` 4.1·4.2·4.3·R1·R4·R5·R10, `docs/phase0-kit.md` 1장

## 맥락 (Context)

서비스는 web·api·ai-gateway 세 개다. api는 SSE로 코파일럿 답을 흘려보낸다. 모델은 자체 호스팅이라(ADR-002) GPU가 필요하고, 데이터와 추론은 Korea Central에 둔다. 예산은 "가성비 기준"이다(R1 2026-11-28).

Korea Central 가용성 점검(2026-11-21, `docs/roadmap.md` R4): Static Web Apps는 생성할 수 없고, Container Apps 서버리스 GPU는 지원하지 않는다(T4는 Japan East가 가장 가깝다). GPU VM NCasT4_v3 계열은 지역에서 쓸 수 있으나 구독별 SKU·할당량은 따로 확인해야 한다.

## 결정 (Decision)

web·api·ai-gateway는 Azure Container Apps(Korea Central, 소비 플랜)에 올리고, Ollama는 같은 가상 네트워크의 GPU VM `Standard_NC4as_T4_v3` 1대(T4 16GB)에 둔다.

사양(`docs/roadmap.md` 4.2, 2026-11-28 결정): Container Apps는 web 최소 0, api·ai-gateway 최소 1. GPU VM은 dev에서 평일 업무 시간만 가동한다. VM은 사설 IP만 갖고 AI 게이트웨이에서만 접근하며 외부 송신을 차단한다.

## 근거 (Rationale)

- 비례성: 서비스가 세 개라 쿠버네티스 운영 부담을 질 이유가 없다(R10 "서비스 3개라 Container Apps 유지").
- 일관성: 로컬 compose와 같은 이미지를 그대로 올리고 환경 변수만 바꾼다(4.1).
- 데이터 위치: 서버리스 GPU가 Korea Central에 없으므로, 추론을 Korea Central에 두려면 GPU VM이 현실적인 선택이다(4.3 "왜 VM인가").
- 비용: T4 최소 사양 1대에 모델 3종(합계 약 8GB, 4비트)이 함께 올라간다. 상위 사양도 T4 1장이라 성능 이득이 없다. Korea Central 종량제 시간당 약 0.65달러, 업무 시간 가동은 상시 가동의 약 3분의 1이라는 기록이 있다(4.2 — 가격은 당시 기록이며 다시 확인하지 않았다).

## 기각 대안 (Rejected Alternatives)

| 대안 | 기각 사유 | 다시 검토할 조건 |
|---|---|---|
| A. AKS(리테일 챗봇 설계) | 서비스 3개에는 과하다(R10 "미적용") | 규모가 커질 때(R10), Phase 3에서 자동화 에이전트를 별도 컨테이너로 나눌 때 함께 검토 |
| B. Container Apps 서버리스 GPU | Korea Central 미지원. Japan East를 쓰면 데이터가 한국 밖으로 나간다(R4, R5 B-2 "보안 검토 필요") | Korea Central에서 지원될 때 |
| C. Functions + Static Web Apps(개발 계획 v3) | Static Web Apps를 Korea Central에 만들 수 없다. v5에서 Container Apps로 바꿨다(R5 B-1 "해소") | 없음 |
| D. 상위 GPU 사양(A10·A100) | T4 1대로 시작한다. 기각이 아니라 평가 미달 때의 예비안이다(R5 B-3) | 표준 구성 평가가 기준에 못 미칠 때 |

## 결과 (Consequences)

- 좋아지는 것: 데모 프로필 배포에서 스케일(api 레플리카 1→3→1), 리비전 롤백, 요청 ID 하나로 api 로그와 게이트웨이 사용량 로그를 잇는 것을 확인했다(`portfolio/captures/azure-ops-2026-11-30.txt`, `docs/progress.md` W11).
- 감수하는 것(오늘까지 드러난 것):
  - **GPU 할당량 0**: 이 구독은 NCASv3_T4 계열 할당량이 여러 리전에서 0이었다. 2026-11-30의 발표용 데모는 사람 결정으로 CPU VM(`Standard_D8s_v5`)과 라이트 프로필(3b)로 배포했고 같은 날 삭제했다(`docs/roadmap.md` R1 2026-11-30, `infra/demo/README.md`). 이는 R5 B-2의 예비안 (4) "임시로 CPU에서 작은 모델"에 해당한다. **표준 설계(GPU VM)는 한 번도 배포·실측하지 못했다.**
  - **관리형 DB 생성 거절**: 같은 구독에서 Korea Central PostgreSQL Flexible Server 생성이 거절됐다(B2s·B2ms `SkuNotAvailable`). 데모는 DB를 VM 안 컨테이너로 돌렸다. 표준 설계의 관리형 DB는 리전·구독 변경 또는 R1 재결정이 필요하다(`docs/progress.md` G3). → **해소(2026-11-30)**: 할당량은 충분했고 범용 `Standard_D2ads_v5`는 생성에 성공해 사양을 바꿨다(ADR-013). 같은 날 T4 할당량도 4 vCPU로 받았다.
  - VM은 상시 과금이고 자동 시작·중지는 표준 설계에만 있다. 데모 프로필에는 없었다.
  - `azd`·`azure.yaml`은 검증하지 못했다(`docs/progress.md` W11). AC-DEV-03-1·03-2는 미충족이다.
- 후속 작업: GPU 할당량 증설 요청(사람 — 2026-11-30 완료, 4 vCPU), B2 배포 파이프라인, 표준 구성 평가(ADR-008), private endpoint 범위(ADR-010 초안), VM 송신 정책(ADR-012 초안).

> 규칙: 결정은 사람이 내린다. Claude는 대안 탐색(plan mode)과 초안을 돕는다. 파일명에 날짜·버전 접미사 금지(Final-Only Rule) — 바뀌면 새 ADR로 supersede.

> **갱신 메모(2026-11-30 결정, roadmap R1; 2026-12-01 보강)**: 위 본문의 "업무 시간 자동 시작·중지"는 **데모 때만 켠다**로 바뀌었다. GPU VM 자동 시작은 기본으로 만들지 않고(Bicep 파라미터 `vmAutoStart`, 기본 false), 자동 종료는 **매일 00:00(KST) 한 시각**으로 모았다(`autoOff`, 시각 `autoOffHour`·`autoOffMinute`): 켜져 있는 GPU VM(할당 해제)·PostgreSQL(중지 — 중지해도 7일 뒤 자동 재시작되므로)·api·ai-gateway 최소 복제본(0)을 그 시각에 끈다. 켜기·끄기는 `infra/scripts/env_up.sh`·`env_down.sh`(미검증). 본문은 고치지 않는다.
