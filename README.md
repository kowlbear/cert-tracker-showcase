# 인증 트래커 — IEC 62443 인증 준비 현황 + 인증 코파일럿 (포트폴리오 공개판)

한국 제조사가 IEC 62443 인증 준비 상황(요구사항·증적·승인·갭)을 회사 단위로 한 곳에서 관리하고, 화면 옆 AI 코파일럿이 **그 회사의 데이터만 근거로** 현황·갭·증적·심사 대비를 답하는 웹앱이다.

> **공개판 안내** — 이 저장소는 비공개 원본 저장소에서 포트폴리오용으로 따로 만든 공개판이다. 원본의 커밋 이력은 들어 있지 않다. 코파일럿 엔진·프롬프트·평가 세트 같은 핵심 부분은 뺐고, 코파일럿 자리에는 같은 인터페이스의 **데모 응답 엔진**을 넣었다. 자세한 내용은 [공개 범위](#공개-범위)를 본다.

## 데모

- 데모 영상: [portfolio/demo/cert-tracker-demo.mp4](portfolio/demo/cert-tracker-demo.mp4) — 2분 30초, 자막, 음성 없음 ([장면표](portfolio/demo.md)). 원본(실제 코파일럿)으로 녹화했다.
- 화면 캡처: [portfolio/captures/](portfolio/captures/) · 발표 슬라이드: [portfolio/presentation/index.html](portfolio/presentation/index.html)
- 공개 데모 링크는 없다. Azure 데모 프로필로 2026-11-30에 하루 배포해 운영 증빙을 남기고 삭제했다([기록](portfolio/captures/azure-ops-2026-11-30.txt)).

| 대시보드 + 코파일럿 답변(근거 칩) | 작업 제안 확인 카드 |
| --- | --- |
| ![대시보드와 코파일럿](portfolio/captures/deck14b-full-dashboard-copilot.png) | ![제안 확인 카드](portfolio/captures/deck14b-s6-proposal-card.png) |
| **자기 승인 거부(409)** | **감사 로그 해시 체인 검증** |
| ![자기 승인 거부](portfolio/captures/m11b-03-self-approval-409.png) | ![감사 체인 검증](portfolio/captures/m11b-05-audit-chain-valid.png) |

캡처의 사람·회사는 모두 가상 데모 데이터다.

## 기능

1. **한 곳에서 관리** — 제품 → 인증 목표(4-1 ML-2, 4-2 SL-2 …) → 요구사항 자동 전개. 증적 N:M 연결, 2단계 승인(자기 승인 방지), 추가 전용 감사 로그(해시 체인), 진척·갭·SL 갭 매트릭스. 대시보드와 코파일럿이 **같은 DB 뷰**를 읽는다.
2. **인증 스킴 규칙** — ISASecure SDLA·CSA·SSA, IECEE CB, TÜV SÜD 자체 인증 등 스킴별 허용 표준·최소 수준·범위 제외·선행 목표를 규칙표로 검사한다([ADR-016](sdd/01_planning/03_architecture/ADR-016-scheme-rules-cra-class.md), [ADR-017](sdd/01_planning/03_architecture/ADR-017-tuvsud-scheme-example2.md), `api/app/services/scheme_rules.py`). TÜV SÜD 경로로 추적하는 예시 회사 데이터(예시 2)도 있다.
3. **회사 데이터에만 근거하는 코파일럿** — LangGraph 그래프(router → gather → worker → critic)가 읽기 도구 9종으로 답하고 근거 칩을 붙인다. 쓰기는 **제안 + 사람 확인**(확인 카드)으로만 반영한다. *(엔진은 공개판에 없음)*
4. **격리·통제를 DB에서** — 회사 격리는 PostgreSQL 행 수준 보안(RLS). 모델은 AI 게이트웨이 별칭(`chat-small`·`chat-large`·`embed`)으로만 부른다. 외부 LLM API 없이 자체 호스팅 모델(Ollama)만 쓴다. 모델에는 사람 이름 대신 `{{member:UUID}}` 토큰만 보낸다(`api/app/copilot/redact.py`).
5. **하이브리드 검색** — PostgreSQL 전문 검색 + pgvector 임베딩([ADR-005](sdd/01_planning/03_architecture/ADR-005-hybrid-search-postgres.md)).

## 아키텍처 (6계층 × 횡단 관심사)

```mermaid
flowchart LR
    WEB["web<br/>React, 코파일럿 패널 SSE"] --> API["api<br/>FastAPI"]
    API --> COP["인증 코파일럿<br/>LangGraph: router, gather, worker, critic"]
    COP --> TOOLS["도구 11종<br/>읽기 9, 제안 2"]
    TOOLS --> DB[("PostgreSQL 16 + pgvector<br/>RLS, 감사 해시 체인")]
    API --> DB
    API --> BLOB[("Blob, Azurite<br/>증적 파일")]
    COP -- "별칭만" --> GW["AI 게이트웨이<br/>LiteLLM, 별칭 3종"]
    GW --> LLM["Ollama<br/>qwen2.5, bge-m3"]
    GW -. "사용량 로그" .-> DB
    OPS["운영<br/>OpenTelemetry, CI, Bicep + azd"] -.-> API
```

| 계층 | 구성요소 |
| --- | --- |
| 1 표현 | web (React, 코파일럿 패널 SSE) |
| 2 애플리케이션 | api (FastAPI, services/, adapters/) |
| 3 오케스트레이션 | 인증 코파일럿(LangGraph), 도구 11종 |
| 4 모델 | AI 게이트웨이(LiteLLM, 별칭 3종), Ollama |
| 5 데이터 | PostgreSQL 16 + pgvector(RLS, 감사 해시 체인), Blob(증적 파일) |
| 6 운영 | OpenTelemetry, CI, Bicep + azd |
| 횡단 | 보안, 비용, 관측, 거버넌스 |

### 코파일럿 질문 하나의 흐름 (원본 기준)

```mermaid
sequenceDiagram
    participant W as web 코파일럿 패널
    participant A as api (FastAPI)
    participant G as LangGraph 그래프
    participant D as PostgreSQL (RLS)
    participant M as AI 게이트웨이 → Ollama
    W->>A: POST /copilot/sessions/{id}/messages
    A->>D: 질문 저장, 이름 → 토큰 치환
    A-->>W: SSE 스트림 시작
    A->>G: 실행
    G->>G: router (시나리오 S1~S5·가드레일 판정)
    G->>D: gather (읽기 도구, 회사 범위만)
    G->>M: worker (모델 답변 생성)
    G->>G: critic (규칙 기반 검사, 필요하면 다시 쓰기)
    G-->>W: agent · token · citation · proposal 이벤트
    A->>D: 답변·도구 기록 저장
    A-->>W: done (또는 error) 하나로 종료
```

공개판은 위 그래프 대신 데모 엔진(`api/app/copilot/runner.py`)이 같은 SSE 이벤트 규약(`events.py`, `sse.py`)으로 답한다. 데모 엔진은 모델을 부르지 않고 대시보드와 같은 DB 뷰를 읽어 고정 형식의 현황을 보낸다.

## 기술 스택

| 영역 | 기술 |
| --- | --- |
| 웹 | React, TypeScript, Vite, Vitest |
| API | Python 3.12, FastAPI, SQLAlchemy, Alembic, Pydantic, uv, ruff, pytest |
| 코파일럿 | LangGraph, LiteLLM(AI 게이트웨이), Ollama(qwen2.5 3b·7b·14b, bge-m3), SSE |
| 데이터 | PostgreSQL 16, pgvector, 행 수준 보안(RLS), Azurite(Blob 에뮬레이터) |
| 인증 | 개발용 dev-login, Microsoft Entra External ID(Azure) |
| 운영 | Docker Compose, Azure Container Apps, GPU VM, Bicep, azd, OpenTelemetry, GitHub Actions |
| 검증 | pytest(실제 PostgreSQL·RLS), Playwright 인수 테스트, 코파일럿 평가 세트 26건 |

## 설계 결정 (ADR)

[색인](sdd/01_planning/03_architecture/INDEX.md) ·
[001 게이트웨이 별칭](sdd/01_planning/03_architecture/ADR-001-ai-gateway-aliases.md) ·
[002 자체 호스팅 모델만](sdd/01_planning/03_architecture/ADR-002-self-hosted-models-only.md) ·
[003 Container Apps + GPU VM](sdd/01_planning/03_architecture/ADR-003-container-apps-gpu-vm.md) ·
[004 LangGraph 그래프와 규칙 기반 critic](sdd/01_planning/03_architecture/ADR-004-langgraph-coordinator-rule-critic.md) ·
[005 PostgreSQL 하이브리드 검색](sdd/01_planning/03_architecture/ADR-005-hybrid-search-postgres.md) ·
[006 행 수준 보안](sdd/01_planning/03_architecture/ADR-006-org-isolation-rls.md) ·
[007 제안 + 사람 확인](sdd/01_planning/03_architecture/ADR-007-copilot-propose-confirm.md) ·
[008 로컬 라이트 모델 프로필](sdd/01_planning/03_architecture/ADR-008-local-model-profile.md) ·
[009 워커 도구 루프](sdd/01_planning/03_architecture/ADR-009-worker-tool-loop.md) ·
[014 표준 모델 14b](sdd/01_planning/03_architecture/ADR-014-standard-model-14b.md) ·
[015 로컬 파일럿 설치](sdd/01_planning/03_architecture/ADR-015-local-pilot-install.md) ·
[016 스킴 규칙·CRA 등급](sdd/01_planning/03_architecture/ADR-016-scheme-rules-cra-class.md) ·
[017 TÜV SÜD 스킴·예시 2](sdd/01_planning/03_architecture/ADR-017-tuvsud-scheme-example2.md)

거버넌스 초안: [AI 영향평가서](sdd/04_verify/01_feature/cert_tracker_ai_impact.md) · [model card](sdd/04_verify/01_feature/copilot_models_model_card.md) · [통제 매핑](sdd/01_planning/09_security/control_mapping.md). 명세·검증 문서 전체는 [sdd/](sdd/README.md)에 있다.

## 평가 결과

코파일럿 평가 세트 26건(시나리오 20 + 가드레일 6), 항목마다 3회, 과반 통과. 기준은 시나리오 16/20, 가드레일 6/6, 라우팅 22/26이다. 평가 세트와 실행기는 공개판에 없고, 리포트 4개의 요약만 있다([evals/](evals/README.md)).

| 실행 | 시나리오 | 가드레일 | 라우팅 |
| --- | --- | --- | --- |
| 로컬 3b, 첫 실행 ([리포트](evals/reports/2026-11-30.md)) | 4/20 | 5/6 | 25/26 |
| 로컬 3b, 고도화 뒤 ([리포트](evals/reports/2026-11-30-8.md)) | 14/20 | 6/6 | 26/26 |
| 표준 모델 14b, 평가 전용 T4 VM ([리포트](evals/reports/2026-12-01-7.md)) | **17/20** | 6/6 | 26/26 |
| 14b + S4-03 처리 ([리포트](evals/reports/2026-12-01-9.md)) | **18/20** | 6/6 | 26/26 |

- 로컬 라이트 프로필(qwen2.5:3b)은 시나리오 기준에 못 미친다. 표준 모델(14b)은 기준을 넘었다.
- 14b 측정은 평가 전용 GPU VM에 Ollama만 올리고 로컬 스택을 붙여서 했다. 표준 구성 전체(관리형 DB·Entra·private endpoint)는 배포하지 않았다([VM 기록](portfolio/captures/eval-vm-14b-2026-12-01.txt)).
- 시나리오 수치는 기준 판정(답 끝에 코드가 덧붙이는 근거 블록을 빼고 채점)이다.

## 내가 맡은 일

1인 프로젝트다(교육 과정 프로젝트).

- 요구 정의, 기능 명세(EARS 형식 인수 기준), 아키텍처와 ADR 결정
- 단계별 게이트 승인, 평가 기준 설정, 검증 결과 확인
- Azure 데모 배포·운영 증빙(스케일, 리비전 롤백, 요청 ID 추적)
- 구현은 Claude Code 역할 에이전트(api·web·db·copilot·infra·qa 등)에 지시서로 맡기고, 결과를 검토했다. 역할 에이전트 지시서와 하네스는 공개판에 없다.

## 로컬 실행 (공개판)

필요한 것: Docker(Compose v2), 호스트에 설치한 [Ollama](https://ollama.com)와 `bge-m3` 모델. 요구사항 검색은 질의를 임베딩하므로 Ollama가 필요하다(없으면 검색 API가 503을 돌려준다. 코드 기준이며 실행으로는 확인하지 않음). 임베딩을 적재하기 전에는 검색 결과가 키워드 순위로만 나온다.

```bash
cp .env.example .env              # 로컬 실행은 예시 값 그대로 쓸 수 있다(.env는 커밋하지 않는다)
# .env: OLLAMA_BASE_URL=http://host.docker.internal:11434  (호스트 Ollama)
ollama pull bge-m3
docker compose up -d --build      # db · migrate(스키마+데모 시드) · blob · mail · ai-gateway · api · web
# 벡터 검색을 쓰려면 임베딩을 한 번 적재한다(요구사항 101건 + 데모 회사 증적 10건)
docker compose exec api python -m app.cli.embed_ingest --org 00000000-0000-0000-0000-00000000d001
```

접속: 웹 http://localhost:5173 · API http://localhost:8000/healthz · 메일 http://localhost:8025

데모 계정(개발용 dev-login, 비밀번호 없이 이메일만 입력, 모두 `db/demo_seed.sql`의 가상 인물):

| 이메일 | 이름 | 회사·역할 |
| --- | --- | --- |
| security@demo.example | 김보안 | 데모전자(주) · admin |
| dev@demo.example | 이개발 | 데모전자(주) · editor |
| viewer@demo.example | 정열람 | 데모전자(주) · viewer |
| admin@other.example | 타사관리자 | 타사산업(주) · admin (격리 확인용) |

예시 2(TÜV SÜD 자체 인증 경로, 가상 회사·제품 NS-500)를 함께 보려면 `.env`에 `SEED_EXAMPLE2=true`를 넣고 `docker compose up -d --build migrate`를 실행한다. migrate가 리비전 0006까지 올린 뒤 예시 2를 넣는다(이미 넣은 시드는 건너뛴다). 계정은 `e2-admin@example2.example`(admin), `e2-viewer@example2.example`(viewer) 등이다. 목표 E2-SDL(4-1 ML-2) → E2-NS500-SL2(4-2 SL-2, 선행 연결), TÜV SÜD 절차 8단계 마일스톤 과업이 들어 있다.

공개판에서 달라지는 점:

- 코파일럿 패널은 데모 응답만 낸다(현황 요약 + 목표 근거 칩). 질문에 맞춘 답변·해설·작업 제안은 나오지 않는다.
- 요구사항 카탈로그(`seed/*.csv`)는 표준별 처음 5행에만 자체 작성 요약·증적 가이드가 있고, 나머지는 비워 두었다.
- 실행 확인 결과는 아래 [공개판 점검](#공개판-점검)에 있다.

## 공개 범위

| 구분 | 내용 |
| --- | --- |
| 공개 | `web/` 전체, `api/` 골격(routers·schemas·db·adapters·services), DB 스키마·마이그레이션, 인증 스킴 규칙·진척 조회, Docker Compose, `infra/`(Bicep·스크립트), `sdd/`(명세·ADR·검증), 평가 리포트 4개 요약, 화면 캡처·데모 영상·발표 슬라이드 |
| 데모 구현으로 대체 | 코파일럿 엔진 `api/app/copilot/`의 그래프·critic·라우팅·gather·프롬프트·도구(약 6,900줄) → `runner.py` 데모 엔진과 최소 자료형 |
| 비공개 | 코파일럿 명세·시스템 프롬프트·도구 스키마·평가 세트(`agent/`), 평가 실행기(`api/app/eval/`), 코파일럿 테스트(`api/tests/copilot/`)와 모델 인수 테스트(`*.model.spec.ts`), 카탈로그 자체 요약(처음 5행 제외), AI 개발 방법론(`.claude/`, 하네스, 프롬프트 문서), 진행 기록·로드맵·할 일 목록 |
| 바꾼 것 | 파일럿 목업의 실제 기업명을 일반 이름으로 교체, 실제 Azure 주소·리소스 접미사를 가림, 발표 표지의 이름·주관 기관 로고·템플릿 배경 제거 |

- `sdd/` 문서와 코드 주석에는 비공개 파일(`agent/…`, `docs/roadmap.md`, `lab.sh` 등)을 가리키는 경로가 남아 있다. 문서 링크는 "(비공개)" 표시로 바꿨다.
- `infra/`의 평가 작업(`job-eval`, `infra/eval-vm/`, `infra/jobs/eval.sh`)은 비공개 평가 실행기를 부르므로 공개판만으로는 동작하지 않는다.
- GitHub Actions 정의는 참고용으로 [infra/github-actions/](infra/github-actions/)에 옮겼다(공개 저장소에서 자동 실행하지 않음). 일부 단계는 비공개 파일을 부른다.

## 공개판 점검

- 비밀값 점검: 원본의 전체 이력과 공개판 파일을 정규식으로 검사했다. 실제 키·토큰·웹훅·비밀번호는 없다. 남은 값은 Azurite 공식 개발 키, `pw` 같은 로컬 자리표시자, `.env.example`의 `change-me` 값뿐이다.
- 실행 확인(2026-12-06, Windows 11 + Docker Desktop, 호스트 Ollama): `docker compose up -d --build`로 서비스 7개가 모두 떴다(migrate는 정상 종료). 마이그레이션 0001~0005와 데모 시드가 적재됐다. 진척 뷰는 T-IS2000-SL2 20.8%·갭 42, T-OTHER 0.0%·갭 54, T-SDLA 38.3%·갭 29다. dev-login → 대시보드 → 코파일럿 데모 응답(스트리밍, 근거 칩 2개, 칩 클릭 이동) → 카탈로그 검색 → 요구사항 상세가 동작했다. 타사 계정의 데모 응답에는 자기 목표만 나온다(회사 격리). 임베딩 적재 뒤 검색 결과에 벡터 순위가 붙는다.
- 예시 2 반영 확인(2026-12-11, 원본 PR 병합분을 옮김): 임시 PostgreSQL 16 컨테이너에서 `pytest` 관련 테스트 54건 통과(스킴 규칙, 예시 2 시드, 파일럿 시드, 진척, 회사 격리). 예시 2를 넣은 뒤에도 데모 수치는 그대로다. web은 `npm run lint`, `npm test` 232건, `npm run build` 통과. `docker compose`로 예시 2를 올려 보는 화면 확인은 하지 않았다.
- 확인하지 않은 것: 공개판 전체 `pytest`, Playwright 인수 테스트, 증적 업로드·승인 흐름, 메일 초대.

## 알려진 제약

- 로컬 라이트 프로필(3b)은 평가 기준 미달이다([ADR-008](sdd/01_planning/03_architecture/ADR-008-local-model-profile.md)).
- 모델 라이선스: 로컬 chat 모델(Qwen Research License)은 비상업이다. 외부 서비스 운영 전에 Apache 2.0 모델로 바꿔야 한다([게이트웨이 설정 주석](ai-gateway/litellm.local.yaml)).
- 표준 본문은 저장소에 없다. 카탈로그는 요구사항 코드·명칭과 자체 요약만 담는다.

## 라이선스

라이선스를 부여하지 않는다(All rights reserved). 포트폴리오 열람용이다.
