# infra/demo — Azure 데모 프로필 (발표용, 오늘 실제로 뜨는 최소 구성)

표준 설계(`infra/`, 커밋 1194ce8)를 건드리지 않고 **GPU 할당량 0·B2/B3 미완** 상황에서 데모 시나리오와 운영 증빙(배포 URL·스케일·리비전 롤백·모니터링)을 얻기 위한 별도 구성이다. 앱 코드는 로컬 compose와 같은 이미지·같은 설정 방식만 쓴다(AUTH_MODE=dev, 비밀번호 DB 연결, Azurite, 라이트 게이트웨이 설정). Korea Central 고정. 리소스를 만드는 명령은 사람이 실행한다(`deploy.sh`).

## 구조

```text
infra/demo/main.bicep            구독 범위. stage 1~3 (아래). RG rg-<환경>(기본 certdemo)
infra/demo/modules/
  identity.bicep   사용자 할당 관리 ID 1개 (ACR pull + Key Vault 비밀 읽기)
  network.bicep    VNet 10.10.0.0/16: snet-aca /26(위임 Microsoft.App), snet-vm /24(NSG), snet-pg /28(위임 PostgreSQL), NAT 게이트웨이, PG 사설 DNS
  data.bicep       Key Vault(RBAC) + 비밀 7개. PostgreSQL 은 여기서 만들지 않는다(아래 차이 표 — VM 의 컨테이너)
  ollama-vm.bicep  Standard_D8s_v5 CPU VM(공용 IP 없음, SSH 키 전용, cloud-init)
  apps.bicep       Container Apps 환경 + Job 3개 + (stage 3) blob·ai-gateway·api·web
infra/demo/cloud-init/ollama-cpu.yaml   Ollama 설치 + qwen2.5:3b·bge-m3 pull
infra/demo/jobs/migrate.sh              마이그레이션 Job 본문(DB·역할 생성, alembic, 시드)
infra/demo/migrate.Dockerfile           migrate 타깃 위에 db/·seed/ 를 얹는 이미지
infra/demo/deploy.sh · teardown.sh · ops-evidence.md
재사용(표준 모듈): infra/modules/monitoring.bicep · registry.bicep · budget.bicep
```

배포 단계(`stage`): 1 = 기반(ID·로그·네트워크·ACR·KV·PG·VM) → 2 = + 환경·Job(이미지 필요) → 3 = + blob·ai-gateway·api·web. 앱은 마이그레이션이 끝난 뒤(stage 3)에 올려 크래시 루프·배포 실패를 피한다.

```text
인터넷 -> web(외부 인그레스, IP 허용 목록) -> nginx /api/ -> http://api (환경 내부 이름, api 는 외부 노출 없음)
api -> http://ai-gateway/v1 (내부) -> http://<VM 사설 IP>:11434 (NSG: ACA 서브넷만)
api -> PostgreSQL(사설, app_user) · http://blob/devstoreaccount1 (Azurite, 내부)
```

web 의 nginx 는 `API_BASE_URL`(템플릿, 실행 시 envsubst)로 업스트림을 받는다. `API_BASE_URL=http://api` 만 주입하고 Host 헤더는 업스트림 이름(`api`)이 쓰이므로 **이미지 수정이 필요 없다**. api 는 외부 인그레스가 없어 IP 제한도 web 한 곳에서만 하면 된다.

## 표준 설계(1194ce8)와의 차이

| 항목 | 표준 설계 | 데모 프로필 | 이유 |
| --- | --- | --- | --- |
| Ollama VM | NC4as_T4_v3 GPU, 드라이버 확장, 모델 다이제스트 고정 | **Standard_D8s_v5 CPU**, 드라이버 없음, 버전·다이제스트 고정 없음 | T4 할당량 0 |
| 모델·게이트웨이 설정 | 표준(`litellm.config.yaml`, chat-large=14b) | **라이트**(`litellm.local.yaml`, chat-large=3b, num_ctx 4096) | CPU |
| 송신 | 부트스트랩 때만 NAT, 이후 차단 2단계 | NAT 상시, **송신 차단 생략**(VM 인터넷 송신 허용) | 모델 pull·이미지 pull, 시간 |
| 인증 | Entra, 앱 → DB·Blob·KV 관리 ID | **AUTH_MODE=dev**, DB 비밀번호, Azurite 연결 문자열 | B3 미완 |
| PostgreSQL | Flexible Server B2s, private endpoint + Entra 인증 | **Ollama VM 안의 Docker 컨테이너**(`pgvector/pgvector:pg16`, 로컬 compose 와 같은 이미지). `migrator` 가 슈퍼유저, 비밀번호 인증, TLS 없음, 백업 없음 — VM 디스크가 없어지면 데이터도 없어진다. 접근은 NSG 로 Container Apps 서브넷 → 5432 만 | 이 구독은 Korea Central 에서 Flexible Server 생성이 거절된다(B2s·B2ms `SkuNotAvailable`). 사람 결정(2026-11-30): 발표용 데모는 이 구성으로 진행. roadmap R1 의 "PostgreSQL B2s" 와 다른 선택이며 표준 설계는 그대로 둔다 |
| Blob | Storage 계정(키 끔) | **Azurite 컨테이너**(임시 저장, 재시작하면 증적 파일 소실) | 어댑터가 dev 모드만 |
| 메일 | ACS | **없음**(Mailpit 도 생략: SMTP 는 TCP 인그레스라 위험). 초대 메일 발송만 실패, 나머지 무관 | 앱은 메일을 발송 시점에만 쓴다(`adapters/mail.py`) |
| Key Vault | private endpoint, 공용 접근 끔 | **공용 접근 켬**(RBAC 만), 배포 PC 에서 비밀 읽기·쓰기 | 배포 스크립트가 PC 에서 접근 |
| 관리 ID | 역할별 5개 | **1개**(ACR pull + KV 읽기) | 단순화 |
| api 인그레스 | 외부 | **내부**(web 프록시 경유) | 노출 면 축소 |
| 자동 시작·중지(Logic App) | 있음 | **없음**(`ollamaAutoShutdownTime` 으로 일일 종료만 선택 가능, 기본 끔) | 발표 전날 밤 배포, Logic 공급자 불필요 |
| 마이그레이션 | B2 몫 | **Job 3개**(migrate·embed·smoke) 수동 실행 | 이번에 필요 |

## VM 크기(D8s_v5) 근거

- 할당량: 리전 vCPU 10, DSv5 계열 10 → 8 vCPU 가 상한에 가깝고 4 vCPU 이하는 느리다. `az vm list-skus`로 Korea Central 제한 없음(zones 1·2·3)을 확인했다.
- RAM 32 GiB: qwen2.5:3b(Q4 약 2GB)+bge-m3(약 1.2GB)+KV 캐시는 16 GiB 로도 들어가지만 8 vCPU 계열(D8)이 32 GiB 라 남는 문제는 없다. `OLLAMA_MAX_LOADED_MODELS=2`, `KEEP_ALIVE=24h` 로 두 모델을 메모리에 상주시켜 냉 시작을 없앤다(게이트웨이 설정에도 `keep_alive: 30m`이 있다).
- 속도는 **측정하지 못했다**. ADR-008 로컬 실측(i7-1360P): 프롬프트 약 36 tok/s, 생성 약 7 tok/s. D8s_v5(8 vCPU = 물리 4코어, AVX-512 지원 Xeon)도 같은 자릿수로 가정한다. 그래서 코파일럿 한 회차가 60~90초 근처일 수 있다(아래 "CPU 타임아웃 선택지").

## 송신 방식 선택

모델·Ollama 설치 파일을 받으려면 VM 송신이 필요하다. 후보: (a) 기본 아웃바운드(서브넷 기본 송신) — 신규 VNet 서브넷은 기본 송신이 막힌 구성이 기본이 되어가고 있어 동작을 확신할 수 없다, (b) VM 공용 IP — 규칙(공용 IP 없음) 위반, (c) **NAT 게이트웨이(선택)** — 공용 IP 는 NAT 에 붙고 VM 에는 없다, 동작이 확실하고 ACA 서브넷의 이미지 pull(ghcr.io·mcr)에도 같이 쓴다. 비용은 시간당 + 처리량 과금이다(단가는 가격 계산기 확인 필요). 모델을 다 받은 뒤 `NAT_ENABLED=false` 로 stage 를 다시 배포하면 송신이 닫히지만 **새 리비전 이미지 pull 이 막힐 수 있으니 발표 뒤에 한다**.

## 마이그레이션·DB 역할 (RLS 유지)

로컬은 `POSTGRES_USER=migrator`(슈퍼유저)로 DB 를 만든다. 관리형 PostgreSQL 의 관리자는 슈퍼유저가 아니므로 `jobs/migrate.sh` 가 다음을 한다.

1. `postgres` DB 에 접속해 **`tracker` DB 를 migrator 소유로 생성**(소유자가 아니면 public 스키마 생성 권한이 없을 수 있어 직접 만든다).
2. `app_user` 를 **일반 로그인 역할(비슈퍼유저·비소유자)** 로 실제 비밀번호와 함께 먼저 생성 → `schema.sql` 의 로컬 기본 비밀번호(`change-me-local-only`) 분기가 실행되지 않는다.
3. `alembic upgrade head` → `db/seed.sh all`(데모 시드 + `litellm` DB 생성). `SEED_PILOT=false`.
4. 끝에 `app_user superuser=false`, `tables owned by app_user=0` 을 출력해 RLS 전제를 확인한다.

LiteLLM 은 로컬 compose 와 같이 `migrator` 연결로 `litellm` DB 를 쓴다(`litellm-database-url`). 앱은 `app_user` 만 쓴다. 확장 `vector`·`pg_trgm` 은 서버 파라미터 `azure.extensions` 허용 목록 + `schema_search.sql` 의 CREATE EXTENSION.

## 환경 변수 (api·embed·smoke 공통, `apps.bicep` 의 `appEnv`)

| 변수 | 값 | 비고 |
| --- | --- | --- |
| `APP_ENV` | `local` | **필수 사실**: `AUTH_MODE=dev` 는 `APP_ENV` 가 `local`·`test` 일 때만 기동한다(`app/config.py resolve_runtime_settings`). `local` 이면 dev-login 이 열리고 코파일럿 로컬 프로필이 자동 선택된다 |
| `AUTH_MODE` | `dev` | 비면 기동 실패 |
| `DATABASE_URL` | KV `database-url` | `app_user` |
| `STORAGE_MODE` `BLOB_CONNECTION_STRING` `BLOB_CONTAINER` | `dev`, Azurite 연결 문자열(`BlobEndpoint=http://blob/devstoreaccount1`), `evidence` | 공개된 Azurite 개발 키. 컨테이너는 첫 사용 때 앱이 만든다 |
| `AI_GATEWAY_URL` `AI_GATEWAY_KEY` | `http://ai-gateway/v1`, KV | 키는 마스터 키와 같은 값(compose 와 같음) |
| `AUTH_SIGNING_KEY` | KV | 32자 이상 |
| `APP_BASE_URL` | `https://web.<환경 도메인>` | |
| `MAIL_MODE` `SMTP_HOST` `SMTP_PORT` | `smtp`, `mail`, `1025` | 메일 서버 없음 |
| `COPILOT_TODAY_OVERRIDE` | `2026-12-10` | 데모 시드 기준일 |
| `EMBED_MODEL` | `embed` | |

게이트웨이 앱: `OLLAMA_BASE_URL=http://<VM 사설 IP>:11434`, `LITELLM_MASTER_KEY`, `LITELLM_DATABASE_URL`.

### CPU 타임아웃 선택지 (값은 바꾸지 않았다. 사람이 고른다)

코파일럿 로컬 프로필(APP_ENV=local 자동): 프롬프트 예산 3000, 출력 상한 400, 목록 5, 도구 줄이기 켬. 현재 걸린 상한:

| 계층 | 값 | 바꾸는 곳 |
| --- | --- | --- |
| 게이트웨이 chat-small / chat-large 타임아웃 | 20초 / 60초(stream 동일), embed 15초 | `ai-gateway/litellm.local.yaml` (앱의 secret 볼륨으로 주입되므로 파일을 고치고 stage 3 재배포) |
| 앱 → 게이트웨이 | `AI_GATEWAY_TIMEOUT_S` 90, `AI_EMBED_TIMEOUT_S` 30, `AI_EMBED_BATCH_SIZE` 16 | appEnv 에 추가 |
| 스트림 전체 | `COPILOT_STREAM_TIMEOUT_S` 90, `COPILOT_REVISION_WINDOW_S` 45 | appEnv 에 추가 |
| 프로필 값 | `COPILOT_PROMPT_TOKEN_BUDGET`(3000)·`COPILOT_MAX_OUTPUT_TOKENS`(400)·`COPILOT_LIST_CAP`(5) | appEnv 에 추가(예: 1800/200/3 은 ADR-008 CPU 값) |
| ACA 인그레스 | 요청 최대 약 240초(고정, 미검증) | — |

느리면 먼저 출력 상한·프롬프트 예산을 줄이는 것이 효과가 크다. 임베딩 Job 이 15초 타임아웃으로 실패하면 `AI_EMBED_BATCH_SIZE` 를 줄이거나 게이트웨이 embed 타임아웃을 늘린다.

## 위험 — AUTH_MODE=dev 노출

dev-login 은 **이메일만 알면 로그인**한다(`security@demo.example` 등 시드 계정 이메일이 문서·화면에 있다). 데이터는 가상 시드뿐이지만 URL 이 공개되면 누구나 코파일럿(CPU 자원)과 증적 업로드를 쓸 수 있다.

- 완화: web 외부 인그레스 **IP 허용 목록**(`ALLOW_CIDRS="a.b.c.d/32,..."` 또는 `ALLOW_MY_IP=1`). 발표장 공인 IP 를 추가한 뒤 `bash infra/demo/deploy.sh apps` 로 재적용(비어 있으면 멈춘다. 전체 공개는 `ALLOW_PUBLIC=1` 을 명시해야 한다. `teardown.sh` 는 그룹 태그 `profile=demo` 가 없으면 삭제하지 않는다). api·gateway·blob·DB·VM 은 외부에 열려 있지 않다.
- 발표 뒤 정리: `CONFIRM=yes bash infra/demo/teardown.sh`(리소스 그룹 삭제). 그 전에 캡처(`portfolio/captures/`).
- **현재 상태(2026-11-30 13:05 KST~)**: 사람 결정으로 IP 제한을 풀어 web 이 인터넷 전체에 열려 있다. 하루만 공개하고 다시 제한하거나 정리한다(맨 아래 "접속 제한").
- **관리 ID 범위**: 관리 ID 하나가 Key Vault 전체의 비밀 읽기 권한을 갖는다. 그래서 api·web·ai-gateway 컨테이너도 관리 ID 토큰으로 `pg-admin-password`(슈퍼유저 `migrator`)를 읽을 수 있고, ai-gateway 는 `litellm-database-url` 로 `migrator` 연결을 직접 갖는다(로컬 compose 와 같은 구조). 앱 코드는 `app_user` 연결만 쓰지만 컨테이너가 탈취되면 RLS 를 우회하는 자격에 닿는다. 표준 설계에서는 migrate Job 용 ID 를 나누고 비밀 단위로 역할을 준다(ADR-011 후속).
- 그 밖의 위험: Key Vault 공용 엔드포인트(RBAC 보호), PostgreSQL TLS 없음(VNet 내부 전용), Azurite 인증 키는 공개 값(내부 전용), VM 송신 열림, 발표 중 공유 URL 유출.

## 비용 요소 (확정 금액 아님. 단가는 가격 계산기 확인 필요)

- Ollama VM D8s_v5: **상시 가동**(자동 종료 기본 끔). 가장 큰 항목. 안 쓸 때 `az vm deallocate`.
- PostgreSQL: 별도 과금 없음(VM 안 컨테이너, VM 디스크 사용).
- Container Apps 소비 플랜: ai-gateway 1 vCPU/2Gi·api 1/2Gi(최대 3)·web 0.25/0.5Gi·blob 0.5/1Gi 상시 1개씩, Job 은 실행 시간만.
- NAT 게이트웨이 + 공용 IP(시간 + GB), ACR Basic, Log Analytics·App Insights(수집 GB), Key Vault(소량), 사설 DNS 영역 1.
- 예산 알림: 월 `BUDGET_USD`(기본 50) 의 50·80·100%. **알림일 뿐 차단이 아니다.** VM 상시 가동이 알림 금액을 넘길 수 있으니 합계는 가격 계산기로 확인한다.

## 리소스 목록 (what-if stage 3 기준, 변경 36건: 생성 34, 미지원 표시 2)

리소스 그룹 · 관리 ID · Log Analytics · App Insights · VNet(서브넷 3) · NSG · NAT + 공용 IP · PG 사설 DNS 영역(+링크, 관리형 복귀 대비로 남김) · ACR · Key Vault(+비밀 7, 역할 할당 1) · NIC · VM · Container Apps 환경 · 앱 4 · Job 3 · 예산.

## 실제 배포 기록 (2026-11-30)

구독 "Azure in Open", Korea Central, 리소스 그룹 `rg-certdemo`. 오케스트레이터가 `deploy.sh`를 단계별로 실행했다.

| 단계 | 결과 | 만난 문제와 조치 |
| --- | --- | --- |
| providers · rg | 완료 | `Microsoft.App` 등록 |
| base | 3번째에 완료 | ① Key Vault Secrets Officer 역할 ID 오타 → 수정. ② **PostgreSQL Flexible Server 생성 불가**(B2s·B2ms 모두 `SkuNotAvailable` — `list-skus`에는 나오지만 이 구독에서는 거절) → PostgreSQL 16 + pgvector를 Ollama VM의 Docker 컨테이너로 올리고(로컬 compose와 같은 이미지, `migrator`가 관리자) NSG에 Container Apps 서브넷 → 5432 허용 규칙 추가. ③ 배포자 역할을 `az role assignment`로 먼저 줬기 때문에 Bicep의 같은 할당은 끔 |
| VM 부트스트랩 | 수동 보완 | cloud-init의 `ollama pull`이 `HOME` 미설정으로 실패 → `HOME=/root`로 다시 실행(스크립트도 수정). PostgreSQL 컨테이너 설치는 `az vm run-command`로 실행했고 cloud-init에는 아직 없다 |
| images | 완료 | api·migrate·web을 로컬 Docker로 빌드해 ACR에 push |
| env · migrate | 완료 | 마이그레이션 Job 성공. 기준 수치 20.8/42 · 0.0/54 · 38.3/29, `audit_event` 17건, `app_user`는 슈퍼유저 아님 |
| apps | 완료 | web·api·ai-gateway·blob 기동 |
| embed | 완료 | control 101건, evidence 10 + 1건 |
| smoke | 코파일럿 항목만 스크립트 실패 | dev-login, 기준 수치, 회사 격리 404, 별칭 3종은 통과. 코파일럿 질문은 스크립트의 SSE 파싱이 이벤트를 0건으로 읽었다 — 같은 질문을 파이썬 클라이언트로 보내면 `done`(32.4초, 이후 13.1초). 스크립트 수정은 남은 일 |

그 밖에 겪은 것: Git Bash가 `/subscriptions/...` 인자를 경로로 바꿔 보내 `az role assignment`가 실패했다(`MSYS_NO_PATHCONV=1`로 해결). PC에 남은 90일 지난 로그인 캐시 때문에 Key Vault·Graph 토큰 발급이 실패했다(`az logout` 후 다시 로그인).

**VM 에 PostgreSQL 을 올린 명령**(수동, `az vm run-command invoke … RunShellScript`. cloud-init·deploy.sh 로 옮기는 일은 남았다): `apt-get install docker.io` → `docker volume create pgdata` → `docker run -d --name pg --restart unless-stopped -p 5432:5432 -v pgdata:/var/lib/postgresql/data -e POSTGRES_USER=migrator -e POSTGRES_PASSWORD=<Key Vault 의 pg-admin-password> -e POSTGRES_DB=postgres pgvector/pgvector:pg16`. 비밀번호는 run-command 의 스크립트 인자로 넘겼다 — VM 의 확장 실행 기록(`/var/lib/waagent/run-command/`)에 남을 수 있다(VM 은 공용 IP·SSH 인바운드가 없고, 정리 때 함께 삭제된다).

운영 증빙(스케일 1→3→1, 리비전 롤백, 요청 ID 로그 추적)의 실행 기록은 `portfolio/captures/azure-ops-2026-11-30.txt`(발표자료 브랜치)에 있다.

**접속 제한**: 배포·검증 동안은 배포 PC의 IP만 허용했고, 2026-11-30 13:05 KST에 사람 결정으로 제한을 풀었다(하루만 공개). 다시 거는 명령:

```bash
az containerapp ingress access-restriction set -n web -g rg-certdemo --rule-name allow-0 --ip-address <허용할 IP>/32 --action Allow
```

정리는 `CONFIRM=yes bash infra/demo/teardown.sh`.
