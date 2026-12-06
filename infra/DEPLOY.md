# 배포 파이프라인 (B2, T19) — 사람이 할 일과 운영 절차

워크플로: `.github/workflows/deploy.yml`(배포), `rollback.yml`(수동 롤백). **작성만 했고 한 번도 실행하지 않았다.** Azure 환경이 없고, 아래 설정은 모두 사람이 한다. 비밀·구독 ID·테넌트 ID는 이 저장소 어디에도 없다.

## 1. 워크플로 구성

| 잡 | 하는 일 | 건너뛰는 조건 |
| --- | --- | --- |
| `gate` | push 인데 변수 `AUTO_DEPLOY` 가 `true` 가 아니면 배포하지 않음. 이미지 태그(기본 커밋 SHA) 검증 | — |
| `build` | 시크릿 스캔 → OIDC 로그인 → `az acr login` → api(`docker build --build-context agent=./agent`)·migrate(`db/`·`seed/` 를 얹은 이미지)·web 빌드·push | 수동 실행에서 `skip_build` |
| `migrate` | `job-migrate` 이미지 교체 후 시작·완료 대기(마이그레이션 ID) | 수동 실행에서 `run_migrate=false` |
| `deploy` | 이전 이미지 기록 → api·web 새 리비전(`--revision-suffix gh<run>-<attempt>`) → Running 대기 → HTTP 스모크(`/healthz`, web `/`) → **실패 시 이전 이미지로 복구** | 앞 잡 실패 |
| `verify` | `job-smoke`(chat-small·chat-large·embed) → `job-verify`(DB 수치 20.8/42, 38.3/29) | deploy 실패 |
| `embed` | `job-embed`(임베딩 ID). 수동 실행에서 `run_embed=true` 일 때만 | 기본 꺼짐 |

- **기본은 수동 실행만.** main 병합 자동 배포는 저장소 변수 `AUTO_DEPLOY=true` 를 설정해야 켜진다(지금은 설정하지 않는다).
- 같은 환경은 동시에 한 번만(`concurrency`, 진행 중 취소 안 함). 아무것도 배포하지 않는 실행(`AUTO_DEPLOY` 가 꺼진 push)은 실행마다 고유한 그룹에 들어가 대기 중인 수동 deploy·rollback 을 밀어내지 않는다.
- `gate` 는 태그 검증을 먼저 하고, 뒤 잡은 `gate`·`build`·`migrate` 결과가 success(또는 의도된 skipped)일 때만 진행한다(`always()` 잡이 gate 실패 뒤 빈 태그로 도는 길을 막음). `id-token: write` 는 Azure 에 로그인하는 잡에만 준다.
- CI 는 인프라를 만들지 않는다(`azd provision`·Bicep 배포는 사람). CI 가 바꾸는 것은 이미지 태그와 Job 실행뿐이다.
- 코파일럿 질문 스모크(SSE)는 CPU/GPU 모델 응답이 느려 워크플로에 넣지 않았다. 필요하면 `infra/scripts/sse_check.py` 로 같은 방식으로 파싱한다(데모 `deploy.sh smoke` 가 쓴다). 표준 환경은 AUTH_MODE=entra 라 dev-login 이 없어 B3·B4 이후에 추가한다.

### 새로 만든 인프라 정의 (미배포·`az bicep build` 만 확인)

`infra/modules/jobs.bicep` 이 수동 Job 7개를 만든다(B4 준비로 `job-pilot-seed`·`job-eval-db`·`job-eval` 3개 추가, 2.6 "B4 절차"). 기존 4개는 다음과 같다: `job-migrate`·`job-verify`(마이그레이션 ID), `job-embed`(임베딩 ID, `ai-gateway-key` 한 개만 읽는 역할을 `data.bicep` 에 추가. 앱 ID 의 Key Vault 역할도 볼트 전체가 아니라 참조하는 비밀 단위로 좁혔다), `job-smoke`(api ID). 스크립트는 `infra/jobs/`(Entra 토큰으로 PostgreSQL 접속). 컨테이너 이미지는 최초 provision 때 자리표시이고 워크플로가 교체한다.

## 2. 사람이 할 일

### 2.1 Azure (순서대로)

1. **태그 값 확정**: 과정 Azure Policy 가 요구하는 `team`·`week`·`owner`. 모든 리소스(Bicep 은 `tagTeam`·`tagWeek`·`tagOwner` 파라미터)와 리소스 그룹에 붙는다. 태그가 없으면 Policy 가 거부한다.
2. **구독·할당량·공급자**: `infra/README.md` 의 3~4번. 특히 아래 2.4(GPU)·2.5(PostgreSQL).
3. **`azd provision`(또는 what-if 확인 후 배포)**: `infra/README.md` 8~9번. 이때 `jobs.bicep` 의 Job 4개와 ACR 이 생긴다. 먼저 `azd provision --preview` 를 보고 확인한다. 2026-11-30에 같은 템플릿으로 `az deployment sub what-if`(자리표시 값)를 돌린 결과는 생성 56건·변경 0·삭제 0이다(`portfolio/captures/azure-whatif-2026-11-30.txt`). 실제 값으로 배포하기 전에 다시 본다. Windows 콘솔(cp949)에서는 `az` 출력이 인코딩 오류로 끊기므로 `chcp 65001` 뒤에 실행한다.
4. **앱 등록(배포 전용)**: Entra 앱 등록 1개 `gh-cert-tracker-deploy` 와 서비스 주체. 클라이언트 시크릿은 만들지 않는다.
5. **federated credential**: 위 앱 등록 > 인증서 및 비밀 > 페더레이션 자격 증명 > GitHub Actions.
   - 발급자 `https://token.actions.githubusercontent.com`, 대상 `api://AzureADTokenExchange`
   - subject: `repo:<소유자>/<저장소>:environment:dev` (GitHub 환경 이름과 정확히 일치). 환경이 늘면 환경마다 1개.
   - 브랜치·PR subject 는 만들지 않는다(환경 보호 규칙으로만 배포).
6. **역할 할당 — 최소 권한(리소스 그룹 `rg-<환경>` 범위, 구독 범위 금지)**:
   - ACR(`cr<토큰>`) 범위: `AcrPush`
   - 리소스 그룹 범위: Container Apps 앱·Job 의 이미지 수정·시작·조회가 되는 역할. 가장 단순한 내장 역할은 `Contributor`(리소스 그룹 한정). 더 줄이려면 `Microsoft.App/containerApps/*`, `Microsoft.App/jobs/*`, `Microsoft.App/managedEnvironments/read` 만 담은 사용자 지정 역할(미검증, 사람이 정함)
   - 필요 없는 것: `Owner`, `User Access Administrator`(역할 할당은 Bicep 을 돌리는 사람이 함), Key Vault 역할(CI 는 비밀을 읽지 않음), 구독 범위 역할
   - 앱·Job 이 쓰는 관리 ID 가 이미지 pull(`AcrPull`)·Key Vault(`Key Vault Secrets User`)를 받는 것은 Bicep 이 이미 한다.

### 2.1.1 배포 때 입력할 앱 설정 값 (기본값 없음, 값을 지어내지 않는다)

`main.parameters.json` 이 `azd env` 값으로 치환한다(`azd env set <이름> <값>`). api 가 `AUTH_MODE=entra`·`MAIL_MODE=acs` 로 기동하려면 모두 필요하다(B3, PR #31).

| azd 환경 값 | Bicep 파라미터 | api 환경 변수 |
| --- | --- | --- |
| `AZURE_ENTRA_TENANT_ID` | `entraTenantId` | `ENTRA_TENANT_ID` |
| `AZURE_ENTRA_CLIENT_ID` | `entraClientId` | `ENTRA_CLIENT_ID` |
| `AZURE_ENTRA_TENANT_SUBDOMAIN` | `entraTenantSubdomain` | `ENTRA_TENANT_SUBDOMAIN` |
| `AZURE_ACS_ENDPOINT` | `acsEndpoint` | `ACS_ENDPOINT` |
| `AZURE_MAIL_FROM` | `mailFrom` | `MAIL_FROM` |

DB·Blob 쪽은 값이 인프라에서 나온다(`DB_AUTH_MODE=entra`, `DB_HOST`·`DB_NAME`·`DB_USER`·`DB_ROLE=app_user`·`DB_SSLMODE=require`, `AZURE_CLIENT_ID`, `STORAGE_MODE=azure`, `BLOB_ACCOUNT_URL`). `DATABASE_URL`·`BLOB_CONNECTION_STRING` 은 주지 않는다.

### 2.1.2 실행 전 사람이 할 일

- `azure/login`·`actions/checkout` 은 커밋 SHA 로 고정했다(`deploy.yml`·`rollback.yml`, 2026-12-01 GitHub API 로 확인: `actions/checkout` v4 = v4.4.0 = `11d5960a…`, `azure/login` v2 = 주석 태그를 역참조한 커밋 `7184910d…`). 주석에 태그를 남겼다. `ci.yml` 은 이 작업 범위 밖이라 `@v4` 그대로다.
- 증적 임베딩(`--org`)은 `run_job.sh` 의 `JOB_ARGS` 로 넘긴다(2.6, 미검증).

### 2.1.3 배포 전에 사람이 할 일(추가)

1. **ACS 리소스에 역할 할당**: 초대 메일 발송 권한을 api ID(`id-api-*`)에 준다. ACS 는 포털에서 만든 리소스라 템플릿이 할당하지 못한다. 필요한 역할 이름은 공식 문서로 확인하지 못했다 — **확인 필요**(ACS 이메일 REST 참조는 액세스 키 서명만 적고, 관리 ID 문서는 역할 이름을 적지 않는다).
2. 표준 배포 전에 평가 VM(`rg-certeval`) 정리(2.4). **(2026-12-01 삭제 완료, T4 사용 0/4 — `sdd/05_operate/01_runbooks/azure_resetup.md`)**

### 2.2 GitHub (값은 사람이 넣는다. 이 목록은 이름만)

- 환경(Settings > Environments): `dev`. 필수 검토자(본인)와 배포 브랜치 `main` 제한을 권장.
- 저장소 또는 환경 **변수**(`vars`, 비밀이 아니라 식별자): `AZURE_CLIENT_ID`(2.1.4 앱의 클라이언트 ID), `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_RESOURCE_GROUP`(`rg-<환경>`), `AZURE_ACR_NAME`(`cr<토큰>`, 도메인 제외 이름)
- 자동 배포를 켤 때만: 변수 `AUTO_DEPLOY=true`
- **비밀(secrets): 없음.** OIDC 라서 클라이언트 시크릿·비밀번호가 필요 없다. 앱 비밀은 Key Vault 참조로만 쓴다.
- 브랜치 보호: main 병합은 `ci` 통과 후(기존). 배포 워크플로는 CI 완료를 기다리지 않으므로, 자동 배포를 켜기 전에 "ci 필수 체크"를 먼저 건다.

### 2.3 첫 실행 전 확인

1. `deploy` 워크플로를 수동 실행하기 전 what-if/preview 결과를 사람이 본다.
2. 처음에는 `skip_build=false`, `run_migrate=true`, `run_embed=false` 로 실행한다. 임베딩은 Ollama VM 모델 준비와 B3(DB Entra 연결 이름)가 끝난 뒤 따로 실행한다.
3. 실행 후 캡처를 `portfolio/captures/` 에 남긴다(Azure 정리 전).

### 2.4 GPU 할당량

Korea Central `Standard NCASv3_T4 Family vCPUs` 4 이상이 필요하다(`az vm list-usage --location koreacentral -o table`). 부족하면 포털에서 할당량 요청(4 vCPU, 사유 기재). 승인 전에는 표준 인프라가 배포되지 않는다. 대안은 CPU 데모 프로필(`infra/demo/`, ADR-008)이다. 요청 결과와 날짜는 사람이 `docs/progress.md` 에 기록한다.

2026-11-30: 사람이 포털에서 요청해 Korea Central `Standard NCASv3_T4 Family` 할당량 **4 vCPU 확보**(리전 vCPU 한도 14 — `az vm list-usage -l koreacentral`로 확인: `cores` 0/14, `Standard NCASv3_T4 Family` 0/4).

**사람이 할 일(표준 배포 전, 2026-12-01 조회 근거)**: `az vm list-usage -l koreacentral -o tsv` 결과 `Standard NCASv3_T4 Family vCPUs` 가 **4/4**(`Total Regional vCPUs` 4/14)이고, 실행 중인 VM 은 없다. 구독 안의 VM 은 `rg-certeval` 의 평가 VM(`vm-eval-ollama`, `Standard_NC4as_T4_v3`) 하나이고 **할당 해제 상태**다. 그래서 **할당 해제된 VM 이 할당량을 차지하는 것으로 보인다**(조회값 기준 — 공식 문서로는 확인하지 못했다. 사용량 집계 지연일 수도 있다). 표준 배포의 GPU VM(4 vCPU)이 `QuotaExceeded` 로 막힐 수 있으므로, 표준 배포 전에 **평가 VM 을 삭제**(평가는 `infra/eval-vm/` 로 다시 만들 수 있음)하거나 T4 할당량을 8 vCPU 로 요청한다. **(2026-12-01 삭제 완료, T4 사용 0/4 — `sdd/05_operate/01_runbooks/azure_resetup.md`)**

### 2.5 관리형 PostgreSQL 이 이 구독·리전에서 거절되는 문제 — **해소(2026-11-30, ADR-013)**

할당량(`flexibleServers/usages`)은 충분했고 Burstable 계열만 거절된다. 범용 `Standard_D2ads_v5` 는 Korea Central 생성 시험에 성공해(약 4분, 시험 후 삭제) 표준 설계의 사양을 그것으로 바꿨다. 리전·구독·Entra·private endpoint 는 그대로다. 아래는 결정 전 기록이다.

2026-11-30 데모 배포에서 Korea Central 의 Flexible Server 생성(B2s·B2ms)이 `SkuNotAvailable` 로 거절됐다(`list-skus` 에는 나옴). 선택지:

| 선택지 | 내용 | 비고 |
| --- | --- | --- |
| A. 구독 변경 | 다른 구독(지원 요청으로 SKU 제한 해제 가능한 구독)에서 표준 인프라 그대로 | R1 결정 유지. 가장 깔끔. Azure 지원 요청으로 제한 해제를 먼저 시도할 수도 있다 |
| B. 리전 변경 | 다른 리전의 Flexible Server | **리전은 Korea Central 고정**(`.claude/rules/infra.md`, 데이터 위치)이라 규칙 변경이 필요하다 |
| C. VM 컨테이너 유지 | 데모처럼 Ollama VM 의 Docker 컨테이너로 PostgreSQL | **R1 결정(관리형 B2s) 변경**이라 사람이 결정. 백업·Entra 인증·사설 엔드포인트가 없고, 이 파이프라인의 `jobs/migrate.sh`(Entra 토큰)는 그대로 못 쓴다(비밀번호 방식으로 바꿔야 함) |

(결정 전에는 A 를 먼저 권했다. 실제로는 같은 구독에서 SKU 만 바꿔 해결했다 — ADR-013.)

### 2.6 B4 절차: 평가·파일럿 시드 (표준 구성이 켜진 뒤, 사람이 순서대로)

전제: `infra/scripts/env_up.sh` 로 켠 상태, `deploy` 워크플로가 끝나 api·migrate 이미지가 ACR 에 있음(Job 이미지는 `run_job.sh` 의 3번째 인자로 바꾼다). 관리형 PostgreSQL 은 private endpoint 뒤라 평가 실행기는 Azure 안의 Job 으로만 돈다.

| 순서 | Job(ID) | 하는 일 | 실행 |
| --- | --- | --- | --- |
| 1 | `job-migrate`(마이그레이션) | `tracker` 스키마·데모 시드·app_user (deploy 가 이미 함) | `deploy` 워크플로 |
| 2 | `job-pilot-seed`(마이그레이션) | `db/pilot_seed.sql`(목업 회사 f001)을 **같은 `tracker` DB** 에 적재. 재실행 안전: `seed.sh` 가 회사 행이 있으면 건너뛰고 단일 트랜잭션. 데모 시드(d001)는 건드리지 않아 20.8/42·38.3/29 가 안 바뀜(`job-verify` 가 d001 로 좁혀 읽음) | `bash infra/scripts/run_job.sh "$RG" job-pilot-seed "$ACR/cert-tracker/migrate:$TAG" 900` |
| 3 | `job-embed`(임베딩) | 파일럿 회사 증적 임베딩. 인자 필요: `JOB_ARGS="--org 00000000-0000-0000-0000-00000000f001"` 로 `run_job.sh` 가 `--args` 를 넘김(이번에 구현, 미검증 — 시작 때 템플릿을 덮어쓰면 템플릿 전체가 바뀐다는 문서 설명이 있어 `--args` 만으로 환경 변수·이미지가 유지되는지 확인 필요) | `JOB_ARGS=... bash infra/scripts/run_job.sh "$RG" job-embed "$ACR/cert-tracker/api:$TAG" 3600` |
| 4 | `job-eval-db`(마이그레이션) | 평가 전용 DB `tracker_eval` 을 지우고 다시 만들어 alembic + 데모 시드(로컬 `harness.py eval` 의 앞부분). 이름은 Job 환경 변수로 고정, 스크립트도 `tracker_eval*` 외엔 거부 | `bash infra/scripts/run_job.sh "$RG" job-eval-db "$ACR/cert-tracker/migrate:$TAG" 1800` |
| 5 | `job-eval`(평가 전용 ID `id-eval-*` = app_user 멤버) | **평가 이미지**(`cert-tracker/api-eval:<태그>`)로 평가 DB 임베딩 적재 → `python -m app.eval.run --runs 3 --no-baseline --profile standard --out-dir /tmp/eval-out --progress-dir /tmp/eval-out/progress`. 리포트·진행 파일은 Blob 컨테이너 `eval-reports` 로 업로드 | `JOB_SET_ENV="EVAL_GIT_COMMIT=$TAG" bash infra/scripts/run_job.sh "$RG" job-eval "$ACR/cert-tracker/api-eval:$TAG" 14400` — **`EVAL_GIT_COMMIT` 은 Job 정의에 남으므로 새 이미지로 돌릴 때마다 함께 넣는다**(빼면 리포트에 이전 커밋이 남는다). `JOB_SET_ENV` 는 `EVAL_GIT_COMMIT`·`EVAL_RUNS` 이름만 받는다 |

- 평가 DB 준비를 별도 Job(`job-eval-db`)으로 둔 이유: 모드를 Job 시작 때 덮어쓰는 `--env-vars` 의 의미(전체 대체인지 병합인지)를 확인하지 못해, 모드를 Job 정의의 환경 변수로 고정했다(`migrate.sh` 의 `MIGRATE_MODE=main|pilot|eval-db`). 마이그레이션 계정은 DB 준비에만, 평가는 평가 전용 ID(`id-eval-*`, app_user 멤버)로 돌아 절대 규칙 2 를 지킨다. 지시서의 "Job 두 개"보다 1개 많다.
- 리포트 회수: `eval-reports` 컨테이너(회사 증적 `evidence` 와 분리). 스토리지는 공용 접근이 꺼져 있고 키 인증도 꺼져 있어, VNet 밖(로컬)에서는 데이터 평면 접근이 안 된다 — **로컬로 회수하는 방법은 미해결**(스토리지 방화벽에 사람 IP 를 임시로 여는 것은 사람이 결정). Job 로그에는 실행기의 요약 줄과 업로드된 파일 이름이 남는다.
- 기준 수치 비교(로컬 결과 대비)는 실행기 출력 기준. 수치가 다르면 시드·테스트를 고치지 말고 원인을 보고한다(규칙 8).

#### 평가 이미지(M1)와 평가 전용 ID(M2)

- **평가 이미지**: `api/Dockerfile` 에 `eval` 단계(api 단계 위에 평가 세트·명세·게이트웨이 설정만 얹음)를 추가했다. 운영 api 이미지에는 평가 세트가 없다. 마지막 단계는 `api` 와 내용이 같은 `default`(`FROM api AS default`)라 타깃 없는 빌드(compose)는 지금과 같은 이미지가 나온다(`--target api` 인 배포 워크플로도 그대로).
  - 빌드: `docker build --target eval --build-context agent=./agent --build-context gateway=./ai-gateway -t <ACR>/cert-tracker/api-eval:<태그> api`. `deploy` 워크플로가 이 빌드·push 를 한다(수동 실행 입력 `build_eval`, 기본 true).
  - 이미지 안 경로(실행기 코드가 저장소 루트를 `/` 로 계산한다 — `/app/app/eval/dataset.py` 의 `parents[3]`): `/agent/eval_set.jsonl`(필수, 없으면 실행 거부), `/agent/agent-copilot-spec.md`(없으면 리포트 명세 버전 unknown), `/ai-gateway/litellm.config.yaml`(+ Job 환경 변수 `EVAL_GATEWAY_CONFIG=litellm.config.yaml`: 실행기가 해시를 직접 계산한다. `EVAL_GATEWAY_CONFIG_SHA256` 은 주지 않는다). 도구·워커 프롬프트는 api 단계가 이미 `/app/agent/` 에 복사한다. 기준선 파일은 필요 없다(`--no-baseline`). 출력은 비루트가 쓸 수 있는 `/tmp/eval-out`.
  - 리포트에 기반 api 이미지와 같은 커밋이 남도록 `EVAL_GIT_COMMIT` 에 이미지 태그(커밋 SHA)를 넣는다 — `run_job.sh` 의 `JOB_SET_ENV` 가 `az containerapp job update --set-env-vars`(기존 변수는 그대로 — 문서 확인)로 더한다.
- **평가 전용 ID `id-eval-*`**: `eval-reports` **컨테이너 범위** Blob 데이터 역할(회사 증적 `evidence` 에는 권한 없음), Key Vault `ai-gateway-key` 한 개 읽기, ACR pull, DB `app_user` 멤버십(`migrate.sh` 가 api·embed ID 와 같은 방식으로 만든다 — `job-migrate` 를 이 변경 뒤에 한 번 다시 실행해야 평가 ID 의 DB 역할이 생긴다).
  - 한계 1: DB 멤버십은 클러스터 전체라 평가 ID 도 기술적으로는 `tracker` 데이터베이스에 `app_user` 로 접속할 수 있다(RLS 와 회사 컨텍스트가 막지만 api ID 와 같은 수준). 평가 DB 로만 좁히려면 DB 별 접속 권한 분리가 필요한데 `app_user` 의 `CONNECT` 가 기본(PUBLIC)이라 이번에는 못 했다.
  - 한계 2: api ID 의 Blob 역할은 스토리지 계정 범위(기존, 이번에 바꾸지 않음)라 api ID 는 여전히 `eval-reports` 에도 쓸 수 있다. 평가 Job 이 더는 api ID 를 쓰지 않을 뿐이다.
- **실행기 변경 반영**(브랜치 `feat/eval-azure-db`, 함께 병합): Job 환경 변수 `APP_ENV=azure`, `EVAL_ALLOW_ENV=azure`(실행기는 local·test 가 아니면 이 값이 `APP_ENV` 와 정확히 같을 때만 돈다), `EVAL_RUN_LOCATION=azure:job-eval`, `DB_AUTH_MODE=entra`·`DB_NAME=tracker_eval`·`DB_ROLE=app_user`·`DB_SSLMODE=require`, `DATABASE_URL` 없음(주면 실행기가 거부). 이전의 "api 쪽에 필요한 것" 목록은 **해소됨(브랜치 `feat/eval-azure-db`)** — 단 실행기·이미지·Job 어느 것도 Azure 에서 돌려 보지 못했다(미검증).
- **일정 주의**: 자정 자동 끄기(매일 00:00 KST, `autoOff`)가 VM 할당 해제·DB 중지·앱 복제본 0 을 한다. 평가 한 번의 근거: 평가 전용 GPU VM + 로컬 스택에서 14b 로 26건×3회가 약 19~20분이었다(`evals/reports/2026-12-01-7`·`-8`·`-10` 의 총 소요 1198·1137·1133초). Azure Job 에서는 실측 전이고 `job-eval` 의 시간 상한은 4시간이다. 그래서 보수적으로 **23:00 이후에는 평가를 시작하지 않는다.** 자정을 넘겨 돌려야 하면 그날 `autoOff` 를 끄고 배포한다. 중간에 끊겨도 실패 알림은 없다(Job 실행 기록에서만 보임) — 한계.

### 2.7 운영: 요청 ID 로 추적(Log Analytics, Container Apps 로그)

텔레메트리(Azure Monitor/App Insights 내보내기)는 보류(2026-12-01 결정)라 요청 ID 추적은 Container Apps 로그 쿼리로 한다. **아래 쿼리는 배포 전이라 실행해 보지 못했다 — 표·열 이름은 Container Apps 로그의 일반적인 이름(`ContainerAppConsoleLogs_CL`, `ContainerAppName_s`, `Log_s`)이다.** 근거는 데모 프로필 기록 `portfolio/captures/azure-ops-2026-11-30.txt` 3절: 그때 같은 방식으로 api 로그(`app.access` 의 JSON 줄에 `"request_id"`, 필드가 줄 단위로 나뉜 `"request.id"`)와 ai-gateway 로그를 같은 요청 ID 로 찾았고, 앱 이름 열 `ContainerAppName_s`·시스템 로그 열(`Reason`)이 출력에 나타난다. 그 기록에는 쿼리 원문이 없고 출력만 있어 열 이름은 출력에서 추정했다.

```kusto
// 요청 ID 하나로 api 와 ai-gateway 로그를 시간순으로(요청 ID 는 응답 헤더 X-Request-Id)
let rid = "<X-Request-Id 값>";
ContainerAppConsoleLogs_CL
| where TimeGenerated > ago(2h)
| where ContainerAppName_s in ("api", "ai-gateway")
| where Log_s has rid
| project TimeGenerated, ContainerAppName_s, Log_s
| order by TimeGenerated asc

// 앱별 로그량(5분 단위) — 켜기·끄기 확인용
ContainerAppConsoleLogs_CL
| where TimeGenerated > ago(30m)
| summarize Lines = count() by ContainerAppName_s, bin(TimeGenerated, 5m)

// 리비전·스케일 이벤트(시스템 로그)
ContainerAppSystemLogs_CL
| where TimeGenerated > ago(1h) and ContainerAppName_s == "api"
| project TimeGenerated, Reason_s, Log_s
```

미검증: 게이트웨이가 요청 ID 를 로그에 남기는 방식(헤더 전달은 코드 규약이나 LiteLLM 로그 줄에 실제로 찍히는지), 새 환경의 테이블 이름(`_CL` 접미사 유무).

## 3. 배포 실패 시 동작

| 실패 지점 | 동작 |
| --- | --- |
| 빌드·push | 이후 잡 중단. 운영 리비전은 그대로 |
| 마이그레이션 Job | 이후 잡 중단(앱 배포 안 함). Job 실행 로그 확인 후 수정해 다시 실행. 마이그레이션은 재실행 안전하게 작성됨 |
| 새 리비전이 Running 이 되지 않음 | `deploy` 실패, 복구 단계가 이전 이미지를 새 리비전으로 다시 배포. Single 모드라 새 리비전이 준비되기 전에는 이전 리비전이 트래픽을 받는다 |
| HTTP 스모크 실패 | 같은 복구 단계 실행 |
| `verify`(별칭·DB 수치) 실패 | 앱은 새 리비전으로 이미 전환된 상태. 자동 복구 하지 않고 워크플로를 실패로 남긴다. 원인이 앱이면 아래 롤백, 수치 불일치면 **시드·테스트를 고치지 말고 원인을 보고**(CLAUDE.md 규칙 8) |
| 복구 자체 실패 | 오류 주석을 남김 → 수동 `rollback` 실행 |

## 4. 롤백 절차

1. 되돌릴 이전 이미지 태그를 정한다: 이전 성공 배포 실행의 요약("이전 api/web 이미지") 또는 `az acr repository show-tags -n <ACR> --repository cert-tracker/api`.
2. Actions > `rollback` > Run workflow: `image_tag` 에 태그 입력. ACR 에 api·web 태그가 있는지 확인한 뒤 새 리비전으로 배포하고 HTTP 스모크를 돌린다.
3. 포털/CLI 로 리비전 확인: `az containerapp revision list -g <RG> -n api -o table`.
4. **DB 는 롤백하지 않는다.** 마이그레이션은 앞으로만 간다. 앱 롤백이 가능하려면 스키마 변경을 호환되게(컬럼 추가 → 사용 → 나중에 삭제) 나눠 배포한다. 스키마를 되돌려야 하면 사람이 별도 마이그레이션을 쓴다.
5. 리비전 모드를 Multiple 로 바꾸면 `az containerapp ingress traffic set --revision-weight <이전>=100` 로 즉시 전환할 수 있다(데모 `ops-evidence.md` 2절). 표준 `apps.bicep` 은 Single 이라 바꾸지 않았다 — 즉시 전환이 필요하면 사람이 결정.

## 5. 미검증 (실행해 보지 못한 것 전부)

- 두 워크플로 전체(GitHub 에서 한 번도 실행·구문 검증 도구 실행 안 함: YAML 로드만 확인, actionlint 없음)
- `azure/login@v2` OIDC, federated credential, 역할 범위 충분성(특히 Job 이미지 수정에 필요한 권한)
- `az containerapp job update/start`, `execution show` 상태 값, `revision show` 의 `runningState` 값 표기
- `jobs.bicep` 의 실제 배포(`az bicep build` 만), Job 의 관리 ID 로 ACR pull
- `jobs/migrate.sh`·`verify.sh`: Container Apps 관리 ID 토큰 엔드포인트, `pgaadauth_create_principal`, 역할 멤버십으로 RLS 가 app_user 정책에 걸리는지(B3 에서 확정), 마이그레이션 ID 가 `v_target_progress` 를 소유자로 읽는지
- `job-embed`: 현재 앱 코드는 `DATABASE_URL`(비밀번호 연결)만 읽어 Entra 연결로는 못 돈다 → **B3 필요**(`api/**` 는 이 작업 범위 밖이라 고치지 않았다)
- **B4 준비 변경 전부 미검증**: `env_up.sh`·`env_down.sh`(한 번도 실행 안 함), `pg-schedule.bicep`(서버 범위 Contributor 로 stop 이 되는지, Logic App 의 GET→조건→POST), `vmAutoStart=false` 일 때 `startLogic` 이 빠지는 배포, `job-pilot-seed`·`job-eval-db`·`job-eval`, `migrate.sh` 의 `MIGRATE_MODE` 분기(평가 DB 삭제·재생성을 Entra 관리자가 할 수 있는지, 새 DB 에서 `alembic`·`vector` 확장·app_user 권한이 `tracker` 와 같이 되는지), `eval.sh` 의 Blob 업로드(관리 ID, 스토리지 PE 경유), `run_job.sh` 의 `--args`, `az containerapp update --min-replicas 0` 뒤 ai-gateway 가 첫 요청에 깨어나는지, GPU 할당량(보고서 참고: 할당 해제된 평가 VM 이 4/4 를 차지하는 것으로 조회됨 — 표준 배포 전에 `rg-certeval` 의 VM 을 지우거나 할당량을 8로 요청) **(2026-12-01 삭제 완료, T4 사용 0/4 — `sdd/05_operate/01_runbooks/azure_resetup.md`)**
- `env_up.sh` 가 DB 가 Starting·Stopping 일 때도 `start` 를 부르는 처리(Ready 가 아니면 무조건 시작 호출)는 확인하지 못했다.
- **평가 이미지 안의 경로**(`/agent/eval_set.jsonl`, `/agent/agent-copilot-spec.md`, `/ai-gateway/litellm.config.yaml`)는 실행기 코드에서 계산했을 뿐 이미지를 빌드해 확인하지 못했다. `api/Dockerfile` 의 `eval` 단계·`default` 단계도 빌드하지 않았다(문법만 눈으로 확인). `default` 단계가 있어도 compose 가 같은 이미지를 얻는지, BuildKit 이 `eval` 이 필요 없는 빌드에서 `gateway` 컨텍스트를 요구하지 않는지.
- `id-eval-*` 의 컨테이너 범위 Blob 쓰기, `ai-gateway-key` 읽기, DB `app_user` 멤버십(`migrate.sh` 가 평가 ID 도 만들고 점검하는지), 자정 자동 끄기 세 일정(VM 할당 해제·DB 중지·앱 복제본 0)의 실행, `JOB_SET_ENV`(`--set-env-vars`)·`JOB_ARGS`(`--args`) 동작, 워크플로의 평가 이미지 빌드·push 단계.
- `.agentic-dev` 의 `deploy_dev`(배포하지 않고 "사람이 `gh workflow run deploy.yml`" 안내 후 실패 코드)·`verify_dev`(`AZURE_RESOURCE_GROUP` 이 있으면 `run_job.sh` 로 job-verify 실행): 구문만 확인했고 실행하지 않았다
- `jobs/migrate.sh`: `pgaadauth_create_principal` 을 `postgres` 데이터베이스 연결에서 부르는 것. **이 함수가 어느 DB 에서 호출 가능한지 실환경 확인 필요**. 점검 쿼리(`rolbypassrls`, `azure_pg_admin` 멤버십)도 실행해 보지 못했다
- `job-embed` 의 환경 변수(`DB_AUTH_MODE=entra`·`DB_ROLE`·`DB_SSLMODE`)가 B3 의 설정 검증(`APP_ENV=azure` 일 때 요구되는 변수 전부)을 통과하는지: `app.cli.embed_ingest`·`smoke` 가 `resolve_runtime_settings` 를 거치는지 확인하지 못했다
- web `minReplicas: 0` 일 때 새 리비전의 `runningState` 판정(0 복제본이면 Running 으로 안 보일 수 있어 deploy 의 대기 루프가 실패할 수 있음)
- gate 가 실패했을 때 `always()` 를 쓰는 잡(migrate·deploy)의 동작(`needs.gate.result == 'success'` 조건으로 막았다고 판단했지만 실행해 보지 못함)
- 러너의 `python` 명령(build 잡의 시크릿 스캔이 `python` 을 부른다. ubuntu-latest 에서 `python3` 만 있을 가능성)
- `skip_build=true` 인데 `image_tag` 가 비면 태그가 커밋 SHA 가 되는데 ACR 에 그 태그가 없을 수 있다(migrate·deploy 가 없는 이미지를 가리켜 실패)
- Key Vault 비밀 단위 역할 전파 지연(Container Apps 가 비밀을 참조하는 시점에 역할이 아직 없으면 리비전 생성 실패 가능 — 재시도로 해결되는지)
