# Azure 자원을 다시 만드는 법 (2026-12-01 전부 삭제한 뒤)

2026-12-01에 과금되는 Azure 자원을 모두 지웠다(사람 결정). 지운 것은 평가 전용 GPU VM의 리소스 그룹 `rg-certeval` 하나다 — VM은 이미 할당 해제 상태였지만 OS 디스크(64GB, 삭제 직전 `az disk list` 조회 SKU `Premium_LRS`)와 고정 공인 IP는 계속 과금되고 있었다. 표준 구성과 데모 프로필은 그 전부터 배포돼 있지 않았다.

이 문서는 나중에 다시 만들 때의 순서만 적는다. 자세한 설명은 각 절이 가리키는 문서에 있다.

## 지금 Azure에 남아 있는 것 (과금 없음)

| 남은 것 | 비고 |
| --- | --- |
| 구독, T4 할당량(Korea Central `Standard NCASv3_T4 Family` 4 vCPU) | 할당량은 자원을 지워도 유지된다. VM을 지워 4/4가 다시 비었다 |
| 리소스 그룹 `NetworkWatcherRG` | Azure가 자동으로 만든 것. 요금 없음 |
| Entra 앱 등록 `gh-cert-tracker-deploy`(GitHub OIDC) | 요금 없음. 역할 할당은 인프라를 만든 뒤에 한다 |
| 공급자 등록(Microsoft.Logic·Communication 등) | 그대로 |

저장소에 남아 있는 것: 인프라 코드(`infra/`), 평가 VM 스크립트(`infra/eval-vm/`), 평가 리포트(`evals/reports/`), VM 기록(`portfolio/captures/eval-vm-14b-2026-12-01.txt`).

## 1. 평가 전용 GPU VM 다시 만들기

표준 구성(14b)의 평가를 다시 돌리거나 모델을 비교할 때만 필요하다. 처음부터 모델을 받기까지 30~40분쯤 걸릴 것으로 본다(추정 — 시간을 잰 기록은 없다. 모델 받기가 대부분이다).

준비: `az login`(기기 코드), SSH 공개 키(`SSH_KEY`로 `.pub` 경로), 로컬 Docker 스택.

```bash
bash infra/eval-vm/vm.sh up        # 리소스 그룹·VM·NSG·자정(KST) 자동 종료. 여기서부터 과금(시간당 약 $0.65)
bash infra/eval-vm/vm.sh driver    # NVIDIA 드라이버
bash infra/eval-vm/vm.sh ollama    # Ollama 설치와 모델 받기(기본 3b·14b·bge-m3)
bash infra/eval-vm/vm.sh tunnel    # 다른 터미널에 띄워 둔다 (localhost:11435)
bash infra/eval-vm/vm.sh warm      # 모델을 미리 올린다
LITELLM_CONFIG=litellm.config.yaml docker compose -f docker-compose.yml -f infra/eval-vm/compose.remote-gpu.yml up -d ai-gateway
./lab.sh verify-gateway && ./lab.sh eval -- --runs 3 --no-baseline
bash infra/eval-vm/vm.sh info      # 리포트에 남길 재현 정보
docker compose up -d ai-gateway    # 로컬 설정으로 되돌리기
bash infra/eval-vm/vm.sh down      # 끝나면 삭제 (잠깐 쉴 때만 stop)
```

알아 둘 것(자세한 내용은 [`infra/eval-vm/README.md`](../../../infra/eval-vm/README.md)):

- `up`은 보안 부팅을 끄고 만든다. 켜 두면 드라이버 모듈이 적재되지 않는다.
- `stop`(할당 해제)은 컴퓨트 요금만 멈춘다. 디스크와 공인 IP 요금은 계속 나가고 T4 할당량도 그대로 차지한다. 며칠 이상 쓰지 않으면 `down`으로 지운다.
- 7b 같은 비교 모델은 `MODELS="qwen2.5:7b bge-m3" bash infra/eval-vm/vm.sh ollama`로 받는다. 지운 VM에 있던 7b는 기본 목록에 없다.
- 공인 IP가 바뀌어 SSH가 막히면 `allow-ip`.
- ssh로 `ollama run`을 직접 실행하지 않는다(멈춘 적이 있다). `warm`을 쓴다.
- 평가는 copilot-engineer가 돌리고 오케스트레이터는 최종 수치만 다시 확인한다.

## 2. 표준 구성 배포 (Phase 1b 재개)

지금은 "실배포 전 단계에서 멈춤"이다(`docs/roadmap.md` R1 2026-12-01). 재개하려면 사람의 지시가 먼저다.

1. 재개 전에 정할 것 8가지: [`standard_deploy_recommendation.md`](standard_deploy_recommendation.md) 8장. 7번(평가 VM 정리)은 이번 삭제로 끝났다.
2. 미리보기: `azd provision --preview`(what-if)로 만들 자원을 확인하고 사람 확인을 받는다.
3. 배포 순서와 값: `infra/README.md`, `infra/DEPLOY.md`. 포털에서 직접 해야 하는 것(Entra External ID, ACS 도메인)도 거기에 있다.
4. 배포 뒤: GitHub OIDC 앱에 역할 할당(AcrPush, 리소스 그룹 Contributor)과 GitHub 환경 변수 `AZURE_RESOURCE_GROUP`·`AZURE_ACR_NAME`.
5. 켜고 끄기: `infra/scripts/env_up.sh`, `env_down.sh`. 매일 00:00(KST)에 켜져 있는 과금 자원을 자동으로 끈다(`autoOff`).

## 3. 로컬 (참고)

Azure와 무관하게 로컬은 그대로 쓸 수 있다.

- 개발 스택: Docker Desktop을 켠 뒤 `docker compose up -d`.
- 파일럿 회사 사내 설치판: [`deploy/local/README.md`](../../../deploy/local/README.md).

## 삭제 기록

| 날짜 | 한 일 | 확인 |
| --- | --- | --- |
| 2026-12-01 | `bash infra/eval-vm/vm.sh down` — `rg-certeval`(VM, OS 디스크, NIC, NSG, 공인 IP, VNet, 드라이버 확장) 삭제 | 아래 "삭제 뒤 확인" |

### 삭제 뒤 확인

2026-12-01 삭제 직후 `az`로 조회한 값이다.

| 조회 | 결과 |
| --- | --- |
| `az group exists -n rg-certeval` | `false` |
| `az group list` | `NetworkWatcherRG` 하나 |
| `az resource list` (구독 전체) | `Microsoft.Network/networkWatchers` 하나(요금 없음) |
| `az network public-ip list` | 0개 |
| `az vm list-usage -l koreacentral` 의 `Standard NCASv3_T4 Family` | 사용 0 / 한도 4 |

확인하지 못한 것: 청구서에 실제로 반영되는 시점(포털의 비용 분석은 하루쯤 늦게 갱신된다).
