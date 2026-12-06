# infra — Azure 인프라 (B1, DEV-03)

Bicep + azd. Korea Central 고정. 이 폴더의 어떤 명령도 **사람이 확인한 뒤** 실행한다(`.claude/rules/infra.md`). 작성 단계에서는 `az bicep build`까지만 돌렸고 리소스를 만들지 않았다.

> 발표용 **데모 프로필**(CPU VM·AUTH_MODE=dev·Azurite)은 `infra/demo/README.md` 를 본다. 이 문서는 표준 설계다.

> 배포 파이프라인(GitHub Actions, 수동 Job, 롤백, 사람이 할 일)은 `infra/DEPLOY.md`.

## 구조

```text
azure.yaml                    azd 정의 (미검증: 작성 PC에 azd 없음)
infra/main.bicep              구독 범위. 리소스 그룹 rg-<환경 이름> 생성 + 모듈 호출
infra/main.parameters.json    azd 환경 변수 치환. 비밀 값은 넣지 않는다
infra/cloud-init/ollama.yaml  VM 부트스트랩(드라이버 대기·Ollama 고정 버전·모델 다이제스트 대조)
infra/modules/
  identity.bicep   관리 ID 6개: web, api(app_user 권한), gateway, migrate(DB Entra 관리자), embed, eval(평가 Job 전용)
  monitoring.bicep Log Analytics + Application Insights
  network.bicep    VNet 10.10.0.0/16 (snet-aca /26, snet-vm /24, snet-pe /24), NSG, 사설 DNS 3개, (부트스트랩 때) NAT
  privateEndpoint.bicep  PE + DNS 영역 그룹 (재사용)
  data.bicep       Blob(키 인증 끔) · Key Vault(RBAC) · PostgreSQL 범용 D2ads_v5 + PE 3개 + 역할 할당 + 비밀 5개
  registry.bicep   ACR Basic(관리자 끔) + AcrPull
  ollama-vm.bicep  NC4as_T4_v3 VM(공용 IP 없음) + GPU 드라이버 확장 + 자정 할당 해제 Logic App(+ vmAutoStart=true 일 때만 평일 시작 Logic App)
  vm-schedule.bicep VM 시작/할당 해제 Logic App(시스템 관리 ID + VM 역할). 할당 해제는 전원 상태를 읽어 켜져 있을 때만 호출
  pg-schedule.bicep 매일 지정 시각에 PostgreSQL 이 켜져 있으면 중지하는 Logic App(서버 범위 Contributor — 서버 삭제·관리자 변경까지 가능한 권한, 아래 "켜기·끄기")
  app-schedule.bicep 매일 지정 시각에 api·ai-gateway 최소 복제본이 1 이상이면 0 으로 내리는 Logic App(앱 두 개 범위 Contributor)
  apps.bicep       Container Apps 환경(Consumption) + web·api·ai-gateway
  budget.bicep     월 예산 알림 50·80·100% (monthlyBudget > 0 일 때만)
```

### 리소스 목록 (정의 기준 약 61개, 반복문 전개 포함)

리소스 그룹 1 · 관리 ID 5 · Log Analytics 1 · App Insights 1 · VNet 1(서브넷 3) · NSG 2 · 사설 DNS 영역 3 + 링크 3 · private endpoint 3 + DNS 영역 그룹 3 · NAT 게이트웨이 1 + 공용 IP 1(부트스트랩 때만) · Storage 1(+blob 서비스·컨테이너) · Key Vault 1 + 비밀 5 · PostgreSQL 서버 1 + 구성 1 + DB 2 + Entra 관리자 1 · ACR 1 · NIC 1 · VM 1 + GPU 확장 1 · 자동 종료 일정 1 · Logic App 2 · Container Apps 환경 1 + 앱 3 · 예산 1 · 역할 할당 약 10.

### 보안 구성 요약

| 항목 | 구성 |
| --- | --- |
| Ollama VM | 사설 서브넷, NIC 공용 IP 없음, SSH 키 전용, NSG 인바운드 11434는 Container Apps 서브넷만 + 나머지 거부, 아웃바운드 인터넷 거부(부트스트랩 때만 80·443 허용, ADR-012) |
| 앱 → DB·Blob·Key Vault | 관리 ID. Blob 공유 키 끔, Key Vault RBAC(비밀 단위 역할: 앱은 참조하는 비밀만, 관리자 비밀번호는 앱 ID 가 못 읽음), PostgreSQL Entra 인증(ADR-011) |
| 공용 접근 | PostgreSQL·Blob·Key Vault 모두 Disabled + private endpoint(ADR-010) |
| 비밀 | secure 파라미터 → Key Vault. 템플릿·파라미터 파일에 값 없음. Container Apps는 Key Vault 참조 |
| 태그 | 모든 리소스(예산 제외: 태그 미지원)와 RG에 team·week·owner. 값은 파라미터 |
| 마이그레이션 ID 분리 | api ID는 DB 관리자가 아니다. 관리자는 `id-migrate-*`(마이그레이션 Job 전용) |

## 파라미터

| 이름 | 필수 | 설명 |
| --- | --- | --- |
| `environmentName` | 예 | azd 환경 이름(2~16자). RG 이름 `rg-<값>` |
| `location` | 아니오 | `koreacentral`만 허용 |
| `tagTeam` `tagWeek` `tagOwner` | 예 | 과정 Policy 필수 태그. **값은 사람이 채운다** |
| `monthlyBudget` `budgetContactEmail` | 아니오(기본 0·빈 값) | **선택**(2026-12-01 결정). `monthlyBudget` 이 0 이면 예산 리소스를 만들지 않는다. 금액은 사람이 정하지 않았다 — 기본값으로 금액을 넣지 않는다. 0 보다 크면 `budgetContactEmail`(알림 수신 메일)도 넣는다(비어 있으면 배포가 거부될 수 있다 — 미검증). 대신 자정 자동 끄기(`autoOff`)가 켜 둔 컴퓨트 비용을 막는다. **켜는 법**: `monthlyBudget` 금액과 `budgetContactEmail`(azd 환경 `AZURE_BUDGET_CONTACT_EMAIL`)을 함께 넣는다 — 금액이 0 보다 큰데 메일이 비면 `budget.bicep` 의 `@minLength(1)` 검사로 배포 검증이 실패한다(미검증). `main.parameters.json` 에는 이 둘이 없다 |
| `ollamaSshPublicKey` | 예 | VM SSH 공개 키 |
| `ollamaVersion` | 예 | 로컬에서 검증한 Ollama 버전(`ollama --version`) |
| `ollamaModels` | 예(digest) | 이름은 `ai-gateway/litellm.config.yaml`과 같게. digest는 `ollama list`의 ID(12자리). 기본값은 표준 구성(3b·14b·bge-m3)의 ID이고 Ollama 0.40.19에서 확인한 값이다. 비면 부트스트랩 실패 |
| `bootstrapEgress` | 아니오(기본 true) | 최초 true, 모델을 받은 뒤 false로 재배포 |
| `postgresAdminPassword` `litellmDbPassword` `litellmMasterKey` `aiGatewayKey` `authSigningKey` | 예(secure) | 파일에 쓰지 않는다. 배포 때 입력 |
| `appBaseUrl` | 아니오 | 비우면 api 기본 도메인 |
| `vmAutoStart` | 아니오(기본 false) | true 면 평일 08:30 GPU VM 자동 시작 Logic App 을 만든다. 기본은 데모 때 `env_up.sh` 로 켠다 |
| `autoOff` `autoOffHour` `autoOffMinute` | 아니오(true·0·0) | **자정 자동 끄기**(2026-12-01 결정). 매일 `autoOffHour:autoOffMinute`(KST, 기본 00:00)에 켜져 있는 과금 자원을 끈다: GPU VM 할당 해제, PostgreSQL 중지(중지해도 7일 뒤 자동 재시작되므로), api·ai-gateway 최소 복제본 0. 세 일정이 같은 시각을 쓴다. `autoOff=false` 이면 셋 다 만들지 않는다(자정을 넘겨 켜 둘 때). 아래 "자정 자동 끄기" 절 |
| `apiMinReplicas` `gatewayMinReplicas` | 아니오(1·1) | api·ai-gateway 최소 복제본. 꺼 둘 때 0 (`env_down.sh` 가 az 로 내린다. 재배포하면 이 값으로 돌아간다) |
| `entraTenantId` `entraClientId` `entraTenantSubdomain` | 예(기본값 없음) | AUTH_MODE=entra 필수 값. 배포 때 입력(`azd env set AZURE_ENTRA_TENANT_ID` 등, 값을 지어내지 않는다) |
| `acsEndpoint` `mailFrom` | 예(기본값 없음) | MAIL_MODE=acs 필수 값(`AZURE_ACS_ENDPOINT`·`AZURE_MAIL_FROM`) |

모델 이름은 `ollamaModels`(인프라)와 게이트웨이 설정에만 있고 앱 코드에는 없다. 외부 LLM API·`*-cloud` 모델은 없다.

## 켜기·끄기 (데모 때만 켠다 — 2026-11-30 결정, roadmap R1)

```bash
infra/scripts/env_up.sh   rg-<환경>   # DB 시작 -> VM 시작 -> job-smoke(모델 3종 확인) -> api·ai-gateway 최소 복제본 1 -> HTTP 스모크
infra/scripts/env_down.sh rg-<환경>   # 복제본 0 -> VM 할당 해제 -> DB 중지 (디스크·저장소·private endpoint·ACR 과금은 남음)
```

- **두 스크립트는 한 번도 실행해 보지 못했다.** 표준 구성이 아직 배포된 적이 없다. 첫 실행은 사람이 지켜본다.
- 리소스 그룹은 인자 또는 `AZURE_RESOURCE_GROUP`. `rg-` 로 시작하고 태그 `azd-env-name`·`team`·`week`·`owner` 가 있고 `rg-<azd-env-name>` 과 같을 때만 움직인다. 그룹 안의 PostgreSQL·`vm-ollama-*` 가 정확히 1개여야 한다.
- 단계가 실패하면 멈춘다(`set -euo pipefail`). Git Bash 용(`MSYS_NO_PATHCONV`, `az` 출력은 `-o tsv`/`-o none`).
- 자정 자동 끄기: 위 `autoOff` — 켜 둔 채 자정을 넘기면 그 시각에 VM·DB·앱 복제본이 꺼진다. 자정을 넘겨 켜 두려면 그날 `autoOff` 를 끄거나(재배포) 자정 뒤 `env_up.sh` 로 다시 켠다.
- DB 중지 자동화: Microsoft Learn 의 "Servers - Stop"(POST `.../flexibleServers/{name}/stop`, 202, api-version 2024-08-01 지원)과 권한 목록(`flexibleServers/stop/action`·`read`)으로 확인했다. `stop/action` 만 가진 내장 역할은 찾지 못해 **서버 한 개 범위의 Contributor** 를 Logic App 관리 ID 에 준다. 최소화의 한계: 그 서버에 대해 stop 뿐 아니라 설정 변경·**서버 삭제·관리자 변경**까지 할 수 있는 권한이다(Logic App 정의를 바꿀 수 있는 사람이 쓸 수 있음).

## 자정 자동 끄기 (2026-12-01 결정: 아직 데모 단계라 켜져 있으면 끈다)

매일 00:00 KST(`autoOffHour`·`autoOffMinute`)에 Logic App(소비 플랜) 세 개가 각각 **켜져 있으면 끈다**(이미 꺼져 있으면 아무 일도 하지 않는다). 모두 시스템 관리 ID 로 ARM 을 부르며 새 비밀이 없다.

| 자원 | Logic App | 동작 | 권한(범위) | 근거 |
| --- | --- | --- | --- | --- |
| GPU VM | `logic-vm-stop-*` | instanceView 로 전원 상태를 읽고 `deallocated` 가 아니면 `POST .../deallocate` | VM 기여자(VM 한 대). 한계: `virtualMachines/*` 를 포함해 그 VM 의 **삭제·구성 변경·확장 설치·Run Command** 까지 가능(`az role definition list` 로 확인, start·deallocate 만 있는 내장 역할은 찾지 못함) | 할당 해제 REST 는 템플릿이 이미 쓰는 수단. DevTest 자동 종료 일정은 쓰지 않는다 — Microsoft Learn "Auto-shutdown a VM" 이 "할당 해제"까지 하는지 적지 않아 확인하지 못했다 |
| PostgreSQL | `logic-pg-stop-*` | 서버를 읽어 `state == Ready` 이면 `POST .../stop` | 서버 범위 Contributor(서버 삭제·관리자 변경까지 가능한 권한이 한계) | Microsoft Learn "Servers - Stop"(202, api-version 2024-08-01 지원), 권한 `flexibleServers/stop/action`·`read` |
| api·ai-gateway | `logic-apps-off-*` | 앱마다 읽어 `template.scale.minReplicas >= 1` 이면 `PATCH` 로 `minReplicas` 만 0 (api 먼저, ai-gateway 다음) | 앱 두 개 각각의 범위 Contributor(앱 변경·삭제·시크릿 읽기까지 가능한 권한이 한계. 더 좁은 내장 역할은 찾지 못함 — 확인 필요) | Microsoft Learn "Container Apps - Update": `PATCH .../containerApps/{name}?api-version=2025-01-01`, JSON Merge Patch, 200/202, 본문 `location` 필수, `template` 변경은 **새 리비전을 만든다**(같은 이미지) |

- **VM 경계**: instanceView GET 이 실패하면 할당 해제를 건너뛴다(끄지 않고 그 실행은 실패로 표시). 읽었는데 상태 항목이 없으면 끈다. `deallocating` 중에도 deallocate 를 부른다(충돌로 실행이 실패로 남을 수 있음 — 미검증).
- **앱 두 개는 병렬**로 처리한다(한쪽 실패가 다른 쪽을 막지 않음).
- **순서**: 세 일정은 서로 독립이라 `env_down.sh`(복제본 0 → VM → DB)의 순서를 보장하지 않는다. 자정이라 앱이 DB 없이 몇 분 떠 있어도 문제없다고 판단했다.
- **실행 기록으로 확인**: 각 Logic App 의 "실행 기록"(포털 Logic App > 개요 > 실행 기록, 또는 `az logic workflow run list`)에서 그 실행을 열면 GET 단계의 출력(전원 상태·서버 state·최소 복제본)이 "그 시각에 무엇이 켜져 있었는지", 조건·POST/PATCH 단계가 "무엇을 껐는지"(조건이 건너뛰어졌으면 이미 꺼져 있었음)를 보여 준다. 실패한 실행은 실패로 표시되지만 알림은 없다.
- **끄기·재배포 주의**: `autoOff=false` 로 재배포하면 이 세 일정이 사라진다. `azd provision` 은 앱 최소 복제본을 파라미터 값으로 되돌린다.
- 미검증: 세 일정 모두 실행해 본 적이 없다. 특히 Container Apps PATCH 가 JSON Merge Patch 로 `scale` 만 바꾸는지(Content-Type 은 문서에 없어 기본 json 으로 보냄), 새 리비전이 Running 이 되는지, 앱 범위 Contributor 로 되는지, 과정 Azure Policy 가 Logic App 을 거부하는지.

## 사람이 할 일 (순서)

1. **태그 값 확정**: 과정 Policy가 요구하는 team·week·owner 값을 받는다. `azd env set AZURE_TAG_TEAM <값>`(week·owner도).
2. **구독·로그인**: `az login`(현재 PC는 토큰이 만료돼 재로그인 필요), `az account show`로 구독 확인.
3. **할당량 확인·요청**: Korea Central `Standard NCASv3_T4 Family vCPUs` 4 이상. `az vm list-usage --location koreacentral -o table`. 부족하면 포털 할당량 요청(4 vCPU). SKU 제한은 `az vm list-skus --location koreacentral --size Standard_NC4as_T4_v3 -o table`. PostgreSQL 할당량은 포털 할당량 화면에 없고 `az rest --method get --url "https://management.azure.com/subscriptions/<구독>/providers/Microsoft.DBforPostgreSQL/locations/koreacentral/resourceType/flexibleServers/usages?api-version=2024-08-01"`로 본다(`DADSv5` 계열 2 이상). `list-skus`·capabilities 조회는 실제 생성 거절을 잡지 못한다(B2s가 "가능"으로 나왔지만 거절됨, ADR-013). 2026-11-30 현재 T4 4 vCPU·D2ads_v5 생성 모두 확인됨. **GPU 할당량이 0이면 배포 불가** — 대안(사람 결정): 다른 GPU SKU·리전, GPU 없는 CPU VM 라이트 프로필(ADR-008).
4. **공급자 등록 확인**: Microsoft.App, Compute, Network, DBforPostgreSQL, KeyVault, Storage, ContainerRegistry, Logic, Consumption, OperationalInsights. 미등록이면 사람이 등록.
5. **모델 다이제스트 확보**: `ollamaModels` 기본값에 표준 구성(chat-small `qwen2.5:3b`, chat-large `qwen2.5:14b`, embed `bge-m3`)의 ID가 들어 있다. 배포 전에 `ollamaVersion`(0.40.19)과 같은 버전에서 `ollama pull` 후 `ollama list`의 ID가 같은지 다시 확인하고, 다르면 값을 고친다. 디스크는 14b 9.0GB·3b 1.9GB·bge-m3 1.2GB(VM 디스크 128GB로 충분), GPU 메모리는 16GB 중 약 12.4GB(14b 9.5·3b 2.2·bge-m3 0.7)를 쓴다. **모델을 더 키울 여유는 없다.** 7b는 표준에서 빼며, 비교용으로 더하면 디스크 약 4.7GB·받는 시간이 늘고, 세 모델 적재 시 실측 12.2GB(nvidia-smi 12191 MiB / 16384 MiB)에 7b(약 4.7~5GB)를 더하면 16GB를 넘어 동시 상주가 안 된다(교체 적재가 일어난다). 실측 출처: `portfolio/captures/eval-vm-14b-2026-12-01.txt`(문서 브랜치에서 추가되며 함께 병합). 모델 이름은 게이트웨이 설정(14b 변경은 `feat/copilot-quality-7b`에 있고 함께 병합)과 같아야 한다.
6. **azd 설치**: https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd . `azd init -e <환경>` 대신 이 저장소의 `azure.yaml`을 쓴다(`azd env new <환경>`).
7. **환경 값 입력**: `azd env set AZURE_LOCATION koreacentral` 등 `.env.example`의 Azure 절 이름 참고. 비밀 5종은 azd 입력 프롬프트로 받는다(프롬프트 동작은 미검증이므로 `main.parameters.json` 치환으로 바꿔도 된다. 단 값을 파일에 커밋하지 않는다). `monthlyBudget`·`budgetContactEmail` 은 선택이라 예산을 쓸 때만 넣는다(기본 0 = 예산 없음).
8. **미리보기**(읽기 전용): `azd provision --preview`, 또는 `az deployment sub what-if -l koreacentral -f infra/main.bicep -p infra/<파라미터>`. 결과를 확인한다.
9. **배포(사람이 실행)**: `azd provision`. 1회차는 `bootstrapEgress=true`. 배포자에게 구독(또는 RG)에 Owner 또는 (Contributor + User Access Administrator)가 필요(역할 할당 때문). Key Vault 비밀은 ARM으로 쓰므로 데이터 평면 역할은 필요 없다.
10. **부트스트랩 확인**: 포털 직렬 콘솔·실행 명령으로 `/var/log/ollama-bootstrap.log`에 `bootstrap done`과 모델 3종 `ok`가 있는지 확인. 다이제스트 불일치로 실패하면 파라미터를 고친다.
11. **송신 차단 전환**: `azd env set` 후 `bootstrapEgress=false`로 `azd provision` 재실행(NAT 제거, 인터넷 송신 거부).
12. **DB 역할 구성**(B2 마이그레이션 Job 몫): `id-api-*`를 DB 역할로 만들고 `app_user` 권한만 부여, `litellm_gw` 역할(비밀번호 = `litellmDbPassword`)과 `litellm` DB 권한, 확장 `CREATE EXTENSION vector, pg_trgm`.
13. **이미지 배포**: B2(GitHub Actions)에서 ACR로 빌드·Container Apps 리비전. 최초 provision의 web·api는 자리표시 이미지다.
14. **평가 VM 정리**: 할당 해제된 평가 VM(`rg-certeval`)이 T4 할당량을 차지하는 것으로 보인다. 표준 배포 전에 삭제하거나 할당량 8 vCPU 를 요청한다(`infra/DEPLOY.md` 2.4). **(2026-12-01 삭제 완료, T4 사용 0/4 — `sdd/05_operate/01_runbooks/azure_resetup.md`)**
15. **ACS 역할 할당**: api ID(`id-api-*`)에 ACS 메일 발송 역할을 준다. 필요한 역할 이름은 확인 필요(`infra/DEPLOY.md` 2.1.3).

## 정리 방법

`azd down --purge`(사람이 실행). Key Vault는 삭제 보호(soft delete 7일 + 퍼지 보호)라 같은 이름 재사용 불가 기간이 있다(이름은 환경·구독 해시라 환경 이름을 바꾸면 회피). 포트폴리오 캡처(`portfolio/captures/`)를 **먼저** 남긴다. Container Apps 환경이 만드는 `ME_` 관리 RG는 환경 삭제 때 같이 지워진다.

## 예상 월 비용 요소 (확정 금액 아님)

단가는 Azure Retail Prices API(`prices.azure.com`, Korea Central, 종량제 정가 USD, 2026-11-30 조회)에서 확인한 것만 적고 나머지는 "가격 계산기 확인 필요"로 둔다. 정가이므로 구독의 실제 청구액(크레딧·할인)과 다를 수 있다. 가정(이 표는 2026-11-28 결정 기준): 평일 업무 시간 가동(08:30~19:00, 월 약 220시간), 그 밖은 중지. **2026-11-30 결정으로 데모 때만 켠다** — 데모 하루(8시간) 계산은 `sdd/05_operate/01_runbooks/standard_deploy_recommendation.md` 5장.

자정을 넘겨 켜 두려면 그날 `autoOff` 를 끄거나 자정 뒤 `env_up.sh` 로 다시 켠다.

| 리소스 | SKU·구성 | 과금 단위 | 가동 가정 | 단가 |
| --- | --- | --- | --- | --- |
| Ollama VM | Standard_NC4as_T4_v3 | 시간당(할당 해제 시 컴퓨트 0) | 월 약 220시간 | 시간당 $0.647 → 약 $142 |
| VM OS 디스크 | StandardSSD 128GB | GB·월(중지해도 과금) | 상시 | 가격 계산기 확인 필요 |
| PostgreSQL | 범용 D2ads_v5, 저장소 32GB | 컴퓨트 시간 + GB·월 | 업무 시간 외 중지 권장(중지해도 7일 후 자동 시작, 저장소는 계속 과금). 범용이라 B2s보다 컴퓨트 단가가 높다 | 컴퓨트 시간당 $0.246(B2s는 $0.104) → 상시 가동(730시간) 약 $180, 업무 시간만(220시간) 약 $54. 저장소는 가격 계산기 확인 필요 |
| Container Apps | Consumption: ai-gateway 1.0 vCPU/2Gi, api 1.0/2Gi 각 상시 1, web 0.25/0.5Gi 최소 0 | vCPU-초·GiB-초·요청, 월 무료분 있음 | 상시 2개 | 가격 계산기 확인 필요 |
| private endpoint | 3개 | 개당 시간 + 처리 GB | 상시 | 가격 계산기 확인 필요 |
| NAT 게이트웨이 + 공용 IP | 부트스트랩 때만 | 시간 + GB | 최초 며칠 | 가격 계산기 확인 필요 |
| 사설 DNS 영역 | 3개 | 영역·월 + 쿼리 | 상시 | 가격 계산기 확인 필요 |
| ACR | Basic | 일 | 상시 | 하루 $0.1666 → 약 $5 |
| Blob | Standard LRS | GB·월 + 트랜잭션 | 증적 소량 | 가격 계산기 확인 필요 |
| Key Vault | Standard | 작업 10,000건당 | 소량 | 가격 계산기 확인 필요 |
| Log Analytics·App Insights | PerGB2018 | 수집 GB | 로그 양에 따라 | 가격 계산기 확인 필요 |
| Logic Apps(소비) | 3~4개(VM 할당 해제, DB 중지, 앱 복제본 0, vmAutoStart 면 VM 시작) | 액션 실행당 | 하루 1~2회 | 사실상 미미(가격 계산기 확인 필요) |

단가를 확인한 항목 중에서는 GPU VM과 PostgreSQL이 가장 크다 — DB를 상시 가동하면 DB(약 $180)가 GPU VM(약 $142)보다 크다. 단가를 확인한 세 항목의 합은 DB 상시 가동 때 약 $327, DB를 업무 시간에만 켜면 약 $201이고, 나머지 항목(Container Apps 상시 2개, private endpoint 3개, 디스크, 로그 등)은 확인하지 않았다. 예산 알림 금액(`monthlyBudget`)은 선택이고 기본 0(만들지 않음)이다 — 정한다면 이 합산에 미확인 항목의 여유를 더해 사람이 정한다. 자정 자동 끄기(`autoOff`: VM 할당 해제·DB 중지·앱 복제본 0, 미검증)가 켜 둔 컴퓨트 비용을 막는다. 금액 알림은 지출을 막지 못한다.

## 알려진 한계·미해결

- **VM 보안 유형·보안 부팅**: 템플릿은 `securityProfile`을 `TrustedLaunch`, `secureBootEnabled: false`, vTPM 유지로 명시했다. 구독·API 버전의 기본값에 기대지 않으려는 것이며, `securityProfile`을 생략했을 때의 기본값은 이 구독에서 검증하지 않았다(웹 검색 요약 기준으로는 구독의 `TrustedLaunchByDefaultPreview` 등록에 따라 달라진다고 하나 미검증). 보안 부팅이 켜져 있으면 NVIDIA 확장이 만든 커널 모듈이 서명되지 않아 적재에 실패한다(평가 VM에서 겪음, `infra/eval-vm/README.md`). 보안 부팅을 끄면서 **감수하는 점**: 부팅 체인의 서명 검증이 없어 서명되지 않은 커널 모듈·부트킷을 막지 못한다. vTPM은 켜 두지만 게스트 증명·부팅 무결성 모니터링 확장이 없어 실효가 작다. 보완으로 기대는 것은 사설 서브넷·공용 IP 없음·부트스트랩 뒤 송신 차단(ADR-012)과 SSH 키 인증만이다. 서명된 드라이버 패키지로 보안 부팅을 유지하는 대안은 후속 과제다.
- **NSG granularity**: 11434는 Container Apps 서브넷 전체에 열린다. api도 네트워크상 닿는다(ADR-012). 완전 분리는 별도 환경.
- **ai-gateway 내부 인그레스**: 같은 환경 안에서만 닿는다(`external: false`). 환경 자체는 공용 LB를 가지며 api·web이 외부 노출이다.
- **api 환경 변수 이름**: B3(PR #31, `feat/b3-azure-adapters`)의 `api/app/config.py`·`.env.example` 이름에 맞췄다(`DB_AUTH_MODE=entra`, `DB_HOST`·`DB_NAME`·`DB_USER`·`DB_ROLE`·`DB_SSLMODE`, `AZURE_CLIENT_ID`, `ENTRA_*`, `ACS_ENDPOINT`·`MAIL_FROM`). B3 병합 전이라 main 의 앱 코드는 아직 이 이름을 읽지 않는다.
- **Log Analytics 공유 키**: Container Apps 환경 로그 연결에 템플릿이 `listKeys()`로 읽는다(값은 파일에 남지 않음).
- **Application Insights**: 연결 문자열 방식(로컬 인증 켬). Entra 인증 전환은 후속.
- **reprovision 시 이미지**: azd 재provision은 web·api를 자리표시 이미지로 되돌릴 수 있다(azd 이미지 보존 패턴 미적용).
- **진단 설정**(KV·PG·Storage → Log Analytics)은 포함하지 않았다.
- **PE 정책 가능성**: 과정 Azure Policy가 NAT 공용 IP·Logic App 등을 거부할 수 있다. what-if로는 알 수 없고 배포 때 드러난다.
