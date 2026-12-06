#!/usr/bin/env bash
# 평가 전용 GPU VM (Git Bash용). 사람(오케스트레이터)이 실행한다. 리소스를 만든다.
# 표준 구성(3b·14b·bge-m3)을 로컬 스택에서 평가하기 위한 최소 구성: GPU VM 한 대 + Ollama. 앱·DB·게이트웨이는 로컬 compose 그대로.
# Ollama 는 VM 의 127.0.0.1:11434 에만 열리고, 이 PC 에서 SSH 터널(로컬 11435)로만 닿는다. 공개되는 것은 SSH(22, 허용 IP 만)뿐.
#
# 사용: bash infra/eval-vm/vm.sh <up|driver|ollama|tunnel|warm|info|status|allow-ip|autoshutdown-off|stop|start|down>
#   up                리소스 그룹·VM·NSG(현재 공인 IP 만 SSH 허용)·자동 종료
#   driver            NVIDIA 드라이버 확장(수 분). 실패하면 원인 안내
#   ollama            Ollama 설치·모델 받기·목록 확인·127.0.0.1 바인딩 확인
#   tunnel            SSH 터널(포그라운드, 로컬 11435 -> VM 11434). 끝내려면 Ctrl+C
#   warm              터널을 통해 MODELS 를 미리 올림(/api/generate, /api/embed). 터널이 떠 있어야 함
#   info              평가 리포트용 재현 정보(ollama 버전·모델 ID·드라이버 버전)
#   status            VM 상태(할당 해제면 상태만), GPU 사용량, 올라온 모델
#   allow-ip          공인 IP 가 바뀌었을 때 NSG 의 SSH 허용 IP 만 갱신
#   autoshutdown-off  자동 종료 일정 끄기
#   stop / start      할당 해제(컴퓨트 과금 중지, 디스크·IP 는 과금) / 다시 시작
#   down              리소스 그룹 삭제(태그 purpose=eval 확인 뒤)
# 환경 변수: ENV_NAME(certeval) SSH_KEY(공개 키 경로, .pub) TAG_TEAM TAG_WEEK TAG_OWNER OLLAMA_VERSION(로컬 ollama --version)
#   SHUTDOWN_UTC(HHmm, 기본 1500 = 자정 KST, off 면 일정을 만들지 않음) MODELS(공백 구분, 기본은 표준 구성 3b·14b·bge-m3. 7b 등 비교 평가는 여기서 지정)
#   WARM_KEEP_ALIVE(기본 30m)
set -euo pipefail
# Git Bash 가 /c/Users/... 경로를 바꾸지 못하게 한다. 대신 아래 KEY_FILE 은 cygpath 로 직접 Windows 경로로 바꿔 넘긴다.
# (이 변수가 켜진 채 /c/Users/... 가 Windows OpenSSH 로 그대로 넘어가면 키를 찾지 못한다)
export MSYS_NO_PATHCONV=1

ENV_NAME="${ENV_NAME:-certeval}"
RG="rg-${ENV_NAME}"
VM="vm-eval-ollama"
NSG_RULE="allow-ssh-my-ip"
LOCATION="koreacentral"
SIZE="Standard_NC4as_T4_v3"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/cert-demo-ollama.pub}"
TAG_TEAM="${TAG_TEAM:-cert-tracker}"; TAG_WEEK="${TAG_WEEK:-7}"; TAG_OWNER="${TAG_OWNER:-kowlbear}"
SHUTDOWN_UTC="${SHUTDOWN_UTC:-1500}"
MODELS="${MODELS:-qwen2.5:3b qwen2.5:14b bge-m3}"
WARM_KEEP_ALIVE="${WARM_KEEP_ALIVE:-30m}"
TAGS=(team="$TAG_TEAM" week="$TAG_WEEK" owner="$TAG_OWNER" purpose=eval)

log() { printf '\n== %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage() { sed -n '2,/^set /{/^set /!p}' "$0"; }

# 개인 키 내용이 az 인자로 넘어가는 일을 막는다
case "$SSH_KEY" in *.pub) ;; *) die "SSH_KEY 는 공개 키(.pub) 경로여야 합니다: $SSH_KEY" ;; esac
case "$MODELS" in *[!A-Za-z0-9._:/\ -]*|"") die "MODELS 에 허용되지 않는 문자가 있습니다" ;; esac

KEY_FILE="${SSH_KEY%.pub}"; command -v cygpath >/dev/null 2>&1 && KEY_FILE="$(cygpath -m "$KEY_FILE")"
vm_ip() { az vm show -d -g "$RG" -n "$VM" --query publicIps -o tsv; }
vm_state() { az vm show -d -g "$RG" -n "$VM" --query powerState -o tsv; }
run_ssh() { ssh -i "$KEY_FILE" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 "azureuser@$(vm_ip)" "$@"; }
# 공인 IP: IPv4 형식인지 검사한다(응답이 오류 페이지일 때 NSG 에 쓰지 않기 위해)
my_ip() {
  local ip
  ip="$(curl -fsS --max-time 10 https://api.ipify.org)" || die "공인 IP 를 알 수 없습니다"
  [[ "$ip" =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || die "공인 IP 응답이 IPv4 형식이 아닙니다"
  for o in "${BASH_REMATCH[@]:1}"; do [ "$o" -le 255 ] || die "공인 IP 응답이 IPv4 형식이 아닙니다"; done
  printf '%s' "$ip"
}

case "${1:-}" in
  up)
    [ -f "$SSH_KEY" ] || die "SSH 공개 키가 없습니다: $SSH_KEY"
    myip="$(my_ip)"
    log "리소스 그룹 $RG"
    az group create -n "$RG" -l "$LOCATION" --tags "${TAGS[@]}" -o none
    log "VM $VM ($SIZE)"
    # 보안 부팅을 끈다: 켜 두면 NVIDIA 확장이 만든 커널 모듈이 서명되지 않아 적재되지 않는다.
    # 2026-11-30 실제 확인: 확장은 Succeeded 인데 nvidia-smi 실패, dkms status 가 added 에서 멈춤,
    # 보안 부팅을 끄고 dkms autoinstall 뒤 정상. CLI 기본값이 바뀌어도 같도록 보안 유형을 명시한다.
    # 공개 키는 $(cat ...) 값으로 넘긴다(경로를 넘기면 MSYS_NO_PATHCONV 환경에서 az 가 못 찾을 수 있음).
    az vm create -g "$RG" -n "$VM" --image Canonical:0001-com-ubuntu-server-jammy:22_04-lts-gen2:latest --size "$SIZE" \
      --admin-username azureuser --ssh-key-values "$(cat "$SSH_KEY")" --authentication-type ssh \
      --security-type TrustedLaunch --enable-secure-boot false \
      --public-ip-sku Standard --nsg-rule NONE --os-disk-size-gb 64 --tags "${TAGS[@]}" -o none
    log "NSG: SSH 는 현재 공인 IP 에서만"
    az network nsg rule create -g "$RG" --nsg-name "${VM}NSG" -n "$NSG_RULE" --priority 1000 --access Allow --protocol Tcp \
      --direction Inbound --source-address-prefixes "${myip}/32" --destination-port-ranges 22 -o none
    if [ "$SHUTDOWN_UTC" = "off" ]; then
      log "자동 종료 일정을 만들지 않음(SHUTDOWN_UTC=off). 끝나면 stop 이나 down 을 직접 실행"
    else
      log "자동 종료 ${SHUTDOWN_UTC} UTC (평가가 길어지면 autoshutdown-off)"
      az vm auto-shutdown -g "$RG" -n "$VM" --time "$SHUTDOWN_UTC" -o none
    fi
    az vm show -d -g "$RG" -n "$VM" --query "{size:hardwareProfile.vmSize,state:powerState}" -o json
    ;;
  driver)
    log "NVIDIA 드라이버 확장"
    az vm extension set -g "$RG" --vm-name "$VM" --publisher Microsoft.HpcCompute --name NvidiaGpuDriverLinux -o none
    if ! run_ssh "nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader"; then
      printf '\nnvidia-smi 실패. 확장이 Succeeded 여도 커널 모듈이 안 올라올 수 있습니다. 진단:\n' >&2
      run_ssh "mokutil --sb-state; dkms status" || true
      die "보안 부팅이 enabled 이거나 dkms 가 added 에서 멈췄다면 README 의 '보안 부팅을 끄는 복구' 절차를 따르세요"
    fi
    ;;
  ollama)
    ver="${OLLAMA_VERSION:-$(ollama --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1 || true)}"
    [ -n "$ver" ] || die "OLLAMA_VERSION 을 정할 수 없습니다"
    case "$ver" in *[!0-9.]*) die "OLLAMA_VERSION 형식이 올바르지 않습니다: $ver" ;; esac
    log "Ollama $ver 설치와 모델: $MODELS"
    # 원격 셸은 -eo pipefail. 설치·받기 실패는 모델 이름과 함께 실패로 끝낸다.
    run_ssh "OLLAMA_VER='$ver' MODELS='$MODELS' bash -s" <<'REMOTE'
set -eo pipefail
if ! command -v ollama >/dev/null; then
  curl -fsSL https://ollama.com/install.sh -o /tmp/ollama-install.sh || { echo "ERROR: Ollama 설치 스크립트를 받지 못함" >&2; exit 1; }
  OLLAMA_VERSION="$OLLAMA_VER" sh /tmp/ollama-install.sh || { echo "ERROR: Ollama 설치 실패" >&2; exit 1; }
fi
ollama --version
# 서비스가 뜰 때까지 기다린다
for _ in $(seq 1 30); do ollama list >/dev/null 2>&1 && break; sleep 2; done
ollama list >/dev/null || { echo "ERROR: ollama 서비스에 닿지 않음" >&2; exit 1; }
failed=""
for m in $MODELS; do
  if ollama pull "$m"; then echo "pulled $m"; else failed="$failed $m"; fi
done
[ -z "$failed" ] || { echo "ERROR: 모델 받기 실패:$failed" >&2; exit 1; }
listing="$(ollama list)"
echo "$listing"
missing=""
for m in $MODELS; do
  want="$m"; case "$m" in *:*) ;; *) want="$m:latest" ;; esac
  echo "$listing" | awk 'NR>1 {print $1}' | grep -qxF "$want" || missing="$missing $m"
done
[ -z "$missing" ] || { echo "ERROR: ollama list 에 없는 모델:$missing" >&2; exit 1; }
# 11434 는 127.0.0.1 에만 열려 있어야 한다
addrs="$(ss -ltn | awk '$4 ~ /:11434$/ {print $4}')"
echo "11434 listen: $addrs"
[ -n "$addrs" ] || { echo "ERROR: 11434 에서 듣는 프로세스가 없음" >&2; exit 1; }
for a in $addrs; do
  [ "$a" = "127.0.0.1:11434" ] || { echo "ERROR: Ollama 가 127.0.0.1 밖($a)으로 열려 있음" >&2; exit 1; }
done
echo "OK: 모델 확인, 127.0.0.1 에만 바인딩"
REMOTE
    ;;
  tunnel)
    log "터널: localhost:11435 -> VM 127.0.0.1:11434 (Ctrl+C 로 종료)"
    # 바인딩은 127.0.0.1 고정(다른 PC 에서 VM 의 Ollama 를 쓰지 못하게)
    ssh -i "$KEY_FILE" -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes -N \
      -L "127.0.0.1:11435:127.0.0.1:11434" "azureuser@$(vm_ip)"
    ;;
  warm)
    # 터널(localhost:11435)로 모델을 미리 올린다. 첫 평가 요청이 모델 적재 시간을 물지 않게 하기 위함.
    # 주의: ssh 로 'ollama run <모델> <프롬프트>' 를 실행하지 않는다. tty 없는 ollama run 이 끝나지 않고 40분간 멈춘 적이 있다(원인 미확인).
    # Git Bash 의 curl 은 한글 본문을 깨뜨리므로 프롬프트는 영문이다.
    curl -fsS --max-time 5 http://localhost:11435/api/version >/dev/null || die "터널이 없습니다. 다른 터미널에서 'bash infra/eval-vm/vm.sh tunnel' 을 먼저 실행하세요"
    for m in $MODELS; do
      log "warm $m (keep_alive $WARM_KEEP_ALIVE)"
      case "$m" in
        *bge*|*embed*)
          curl -fsS --max-time 600 -o /dev/null http://localhost:11435/api/embed \
            -d "{\"model\":\"$m\",\"input\":\"warm up\",\"keep_alive\":\"$WARM_KEEP_ALIVE\"}" ;;
        *)
          curl -fsS --max-time 600 -o /dev/null http://localhost:11435/api/generate \
            -d "{\"model\":\"$m\",\"prompt\":\"Reply with OK.\",\"stream\":false,\"keep_alive\":\"$WARM_KEEP_ALIVE\",\"options\":{\"num_predict\":8}}" ;;
      esac
      echo "warmed $m"
    done
    ;;
  info)
    # 평가 리포트에 남길 재현 정보. 'ollama list' 의 ID 12자리가 모델 식별자다.
    log "재현 정보"
    run_ssh "echo '[ollama --version]'; ollama --version; echo '[ollama list]'; ollama list; echo '[nvidia-smi]'; nvidia-smi --query-gpu=name,driver_version --format=csv,noheader"
    ;;
  status)
    state="$(vm_state)"
    az vm show -d -g "$RG" -n "$VM" --query "{state:powerState,size:hardwareProfile.vmSize}" -o json
    if [ "$state" != "VM running" ]; then
      echo "VM 이 실행 중이 아니라 ssh 를 시도하지 않습니다($state). 'start' 로 시작하세요"
    else
      run_ssh "nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv,noheader; ollama ps"
    fi
    ;;
  allow-ip)
    myip="$(my_ip)"
    log "NSG 규칙 $NSG_RULE 의 허용 IP 를 현재 공인 IP 로 갱신"
    az network nsg rule update -g "$RG" --nsg-name "${VM}NSG" -n "$NSG_RULE" --source-address-prefixes "${myip}/32" -o none
    echo "갱신 완료(SSH 22 는 현재 공인 IP /32 만 허용)"
    ;;
  autoshutdown-off)
    log "자동 종료 일정 끄기"
    az vm auto-shutdown -g "$RG" -n "$VM" --off -o none
    echo "꺼짐. 끝나면 stop 이나 down 을 직접 실행하세요"
    ;;
  stop)  az vm deallocate -g "$RG" -n "$VM" -o none; vm_state ;;
  start) az vm start -g "$RG" -n "$VM" -o none; vm_state ;;
  down)
    [ "$(az group show -n "$RG" --query tags.purpose -o tsv 2>/dev/null)" = "eval" ] || die "$RG 에 purpose=eval 태그가 없습니다. 지우지 않습니다"
    log "리소스 그룹 $RG 삭제"
    az group delete -n "$RG" --yes
    az group exists -n "$RG"
    ;;
  *) usage; exit 1 ;;
esac
