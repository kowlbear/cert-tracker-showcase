# 평가 전용 GPU VM

표준 구성의 모델(chat-large = 14b)을 **로컬 스택에서** 평가하기 위한 최소 구성이다. 표준 배포(`infra/`)나 데모 프로필(`infra/demo/`)과 별개다.

- 만드는 것: 리소스 그룹 `rg-certeval`, GPU VM 한 대(`Standard_NC4as_T4_v3`, Ubuntu 22.04), 공용 IP, NSG, 자동 종료 일정
- 앱·DB·게이트웨이는 로컬 compose 그대로다. 게이트웨이만 `litellm.config.yaml`(표준)로 바꾸고 Ollama 주소를 터널로 돌린다
- Ollama는 VM의 127.0.0.1:11434에만 열린다(`ollama` 단계가 확인하고, 다른 주소로 열려 있으면 실패한다). 터널도 로컬 127.0.0.1에만 묶는다
- 회사 데이터는 VM에 저장되지 않는다. 평가 프롬프트(데모 시드 기반)가 터널로 Ollama에 전달될 뿐이다

## 인프라 규칙과 다른 점

`.claude/rules/infra.md`의 Ollama VM 망 구성(사설 서브넷, 공용 IP 없음, 게이트웨이에서만 11434, 외부 송신 차단)을 이 임시 구성은 따르지 않는다. 이 VM은 공용 IP가 있고, SSH(22)만 작업 PC의 공인 IP /32에서 허용하며, 송신은 열려 있다(Ollama 설치와 모델 받기에 필요). 회사 데이터는 두지 않고, 평가가 끝나면 리소스 그룹을 삭제한다. 표준 배포의 망 구성은 `infra/main.bicep`이 맡는다.

## 순서

```bash
bash infra/eval-vm/vm.sh up        # VM (과금 시작). 자정 KST 자동 종료가 걸린다
bash infra/eval-vm/vm.sh driver    # NVIDIA 드라이버 (실패하면 아래 '보안 부팅을 끄는 복구')
bash infra/eval-vm/vm.sh ollama    # Ollama·모델·바인딩 확인
bash infra/eval-vm/vm.sh tunnel    # 다른 터미널에 띄워 둔다 (localhost:11435)
bash infra/eval-vm/vm.sh warm      # 모델을 미리 올린다 (터널 필요)
LITELLM_CONFIG=litellm.config.yaml docker compose -f docker-compose.yml -f infra/eval-vm/compose.remote-gpu.yml up -d ai-gateway
./lab.sh verify-gateway && ./lab.sh eval -- --runs 3 --no-baseline
bash infra/eval-vm/vm.sh info      # 리포트에 남길 재현 정보
docker compose up -d ai-gateway    # 로컬 프로필로 되돌리기
bash infra/eval-vm/vm.sh down      # 리소스 그룹 삭제 (잠깐 쉴 때는 stop)
```

평가가 자정을 넘길 것 같으면 시작 전에 `autoshutdown-off`를 실행하거나 `SHUTDOWN_UTC=off bash infra/eval-vm/vm.sh up`으로 만든다(일정을 만들지 않는다). 끈 뒤에는 끝나는 대로 `stop`이나 `down`을 직접 실행한다.

## 하위 명령 요약

| 명령 | 하는 일 |
| --- | --- |
| `up` | 리소스 그룹·VM(TrustedLaunch, 보안 부팅 끔)·NSG·자동 종료 |
| `driver` | NVIDIA 확장. 뒤이은 `nvidia-smi`가 실패하면 `mokutil --sb-state`·`dkms status`를 출력하고 실패로 끝낸다 |
| `ollama` | 설치·모델 받기·`ollama list` 확인·127.0.0.1 바인딩 확인. 어느 하나라도 실패하면 모델 이름과 함께 실패 |
| `tunnel` | SSH 터널(로컬 11435 → VM 11434) |
| `warm` | 터널로 `MODELS`를 `/api/generate`(임베딩 모델은 `/api/embed`)로 미리 올림. `keep_alive`는 `WARM_KEEP_ALIVE`(기본 30m) |
| `info` | `ollama --version`, `ollama list`(ID 12자리), `nvidia-smi` 드라이버 버전을 한 번에 출력 |
| `status` | VM 상태. 할당 해제 상태면 ssh 없이 상태만 출력 |
| `allow-ip` | 공인 IP가 바뀌어 SSH가 막힐 때 NSG 허용 IP만 갱신 |
| `autoshutdown-off` | 자동 종료 일정 끄기 |
| `stop` / `start` / `down` | 할당 해제 / 시작 / 리소스 그룹 삭제 |

## 환경 변수

`ENV_NAME`, `SSH_KEY`(공개 키 `.pub` 경로, 아니면 멈춘다), `TAG_TEAM`·`TAG_WEEK`·`TAG_OWNER`, `OLLAMA_VERSION`(기본은 로컬 `ollama --version`), `SHUTDOWN_UTC`(기본 1500, `off`면 일정 없음), `MODELS`, `WARM_KEEP_ALIVE`.

표준 구성은 기본값(3b·14b·bge-m3, GPU 메모리 약 12.4GB/16GB라 더 큰 모델은 못 올린다)이다. 비교 평가(예: 7b)는 `MODELS`로 받는다. 예: `MODELS="qwen2.5:7b bge-m3" bash infra/eval-vm/vm.sh ollama`, 같은 값으로 `warm`. 게이트웨이 쪽 별칭 매핑은 커밋하지 않는 임시 설정 파일로 만들어 `LITELLM_CONFIG`에 넘긴다. 표준 `ai-gateway/litellm.config.yaml`은 바꾸지 않는다.

## 보안 부팅을 끄는 복구

보안 부팅이 켜져 있으면 NVIDIA 확장이 만든 커널 모듈이 서명되지 않아 적재되지 않는다. 증상은 확장은 Succeeded인데 `nvidia-smi`가 실패하고 `dkms status`가 `added`에서 멈추는 것이다(2026-11-30 확인). `up`은 처음부터 보안 부팅을 끄고 만든다. 이미 만든 VM이 이 상태이면:

```bash
bash infra/eval-vm/vm.sh stop                      # 할당 해제
az vm update -g rg-certeval -n vm-eval-ollama --enable-secure-boot false
bash infra/eval-vm/vm.sh start
# VM 안에서: sudo dkms autoinstall   (이어서 nvidia-smi 확인)
```

## 주의

- ssh로 `ollama run <모델> '<프롬프트>'`를 실행하지 않는다. 이 명령이 끝나지 않고 40분간 멈춘 적이 있다(원인은 확인하지 못했다. tty 없는 `ollama run`으로 추정). 모델을 미리 올릴 때는 `warm`(터널 + `/api/generate`)을 쓴다.
- Git Bash의 curl은 한글 본문을 깨뜨린다. 직접 호출할 때는 영문 프롬프트를 쓴다.
- Git Bash에서 `MSYS_NO_PATHCONV=1`이 켜져 있으면 Windows OpenSSH에 `/c/Users/...` 경로가 그대로 넘어가 키를 못 찾는다. 스크립트는 `cygpath`로 우회하고, `az`에는 공개 키 경로가 아니라 `$(cat …)` 값을 넘긴다.
- 공인 IP가 바뀌면(`ssh` 시간 초과) `allow-ip`를 실행한다.

## 비용 (Korea Central 정가, 2026-11-30 조회)

VM 시간당 $0.647. `stop`(할당 해제)이면 컴퓨트는 0이고 디스크·공용 IP만 과금된다. 자동 종료는 기본 매일 15:00 UTC(자정 KST)다.

## 실행 기록

`docs/progress.md`의 해당 행과 `evals/reports/`.
