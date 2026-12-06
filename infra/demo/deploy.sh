#!/usr/bin/env bash
# 인증 트래커 Azure 데모 프로필 배포 (Git Bash용). 사람(오케스트레이터)이 실행한다. 리소스를 만든다.
#
# 사용: bash infra/demo/deploy.sh <단계>      (단계 없이 실행하면 사용법 출력)
#   단계: providers rg base secrets images env migrate apps ollama-wait embed smoke urls
#         whatif(읽기 전용 미리보기) | all(providers~urls 전부 순서대로)
# 지시서 ①~⑩ 대응: ①providers ②rg ③base ④secrets ⑤images ⑥env+apps(2단계 배포를 둘로 나눔) ⑦migrate ⑧embed ⑨smoke ⑩urls
# 실제 실행 순서: providers -> rg -> base -> secrets -> images -> env -> migrate -> apps -> ollama-wait -> embed -> smoke -> urls
#
# 환경 변수(모두 선택): ENV_NAME(certdemo) IMAGE_TAG(demo) TAG_TEAM TAG_WEEK TAG_OWNER BUDGET_USD(50) BUDGET_EMAIL
#   ALLOW_CIDRS(쉼표 구분 CIDR) ALLOW_MY_IP=1(현재 공인 IP 추가) ALLOW_PUBLIC=1(위 둘이 다 비어도 전체 공개를 명시 허용, 없으면 멈춤)
#   SSH_KEY(공개 키 경로)
#   OLLAMA_VM_SIZE(Standard_D8s_v5) OLLAMA_AUTO_SHUTDOWN(HHmm KST, 기본 끔) NAT_ENABLED(true)
# 비밀(DB 비밀번호·게이트웨이 키·서명 키)은 이 스크립트가 실행 시점에 무작위로 만들어 Key Vault 에만 넣는다.
# 화면·로그·파일에 출력하지 않는다. 주의: az CLI 인자로 배포에 전달되므로 이 PC 의 프로세스 목록에는 잠깐 보인다.
set -euo pipefail
set +x

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BICEP="$ROOT/infra/demo/main.bicep"
ENV_NAME="${ENV_NAME:-certdemo}"
RG="rg-${ENV_NAME}"
LOCATION="koreacentral"
IMAGE_TAG="${IMAGE_TAG:-demo}"
TAG_TEAM="${TAG_TEAM:-cert-tracker}"
TAG_WEEK="${TAG_WEEK:-7}"
TAG_OWNER="${TAG_OWNER:-kowlbear}"
BUDGET_USD="${BUDGET_USD:-50}"
OLLAMA_VM_SIZE="${OLLAMA_VM_SIZE:-Standard_D8s_v5}"
OLLAMA_AUTO_SHUTDOWN="${OLLAMA_AUTO_SHUTDOWN:-}"
NAT_ENABLED="${NAT_ENABLED:-true}"
DEMO_ORG_ADMIN="security@demo.example"
OTHER_ORG_ADMIN="admin@other.example"
PY=""
for c in python3 python py; do   # Windows Store 의 python3 스텁은 실행하면 실패하므로 실제로 돌려 본다
  if command -v "$c" >/dev/null 2>&1 && "$c" -c "import sys" >/dev/null 2>&1; then PY="$c"; break; fi
done

log() { printf '\n== %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "$1 가 필요합니다"; }

tmpfiles=()
cleanup() { [ ${#tmpfiles[@]} -gt 0 ] && rm -rf "${tmpfiles[@]}" || true; }
trap cleanup EXIT

ensure_extensions() {
  for ext in containerapp log-analytics; do
    az extension show -n "$ext" >/dev/null 2>&1 || az extension add -n "$ext" -y --only-show-errors
  done
}

# ---------- 비밀 ----------
rand_hex() { if command -v openssl >/dev/null; then openssl rand -hex "$1"; else "$PY" -c "import secrets,sys;print(secrets.token_hex(int(sys.argv[1])))" "$1"; fi; }

token_claim() {
  az account get-access-token --query accessToken -o tsv 2>/dev/null | "$PY" -c "
import sys, json, base64
t = sys.stdin.read().strip().split('.')
if len(t) > 1:
    p = t[1] + '=' * (-len(t[1]) % 4)
    print(json.loads(base64.urlsafe_b64decode(p)).get(sys.argv[1], ''))
" "$1" 2>/dev/null || true
}

kv_name() { az keyvault list -g "$RG" --query "[0].name" -o tsv 2>/dev/null || true; }

# KV 가 이미 있으면 거기서 읽는다(재실행해도 값이 바뀌지 않게). 읽지 못하면 새로 만들지 않고 멈춘다(DB 비밀번호 불일치 방지).
load_secrets() {
  local kv; kv="$(kv_name)"
  if [ -n "$kv" ]; then
    local n
    for n in pg-admin-password app-user-password litellm-master-key ai-gateway-key auth-signing-key; do
      local v; v="$(az keyvault secret show --vault-name "$kv" --name "$n" --query value -o tsv 2>/dev/null || true)"
      [ -n "$v" ] || die "Key Vault($kv)에서 $n 을 읽지 못했습니다. 역할 전파(최대 약 5분)를 기다린 뒤 다시 실행하세요. 새 값을 만들지 않습니다."
      case "$n" in
        pg-admin-password) S_PG="$v" ;;
        app-user-password) S_APP="$v" ;;
        litellm-master-key) S_MASTER="$v" ;;
        ai-gateway-key) S_GW="$v" ;;
        auth-signing-key) S_SIGN="$v" ;;
      esac
    done
    echo "비밀: Key Vault 의 기존 값을 사용합니다(값은 출력하지 않음)"
  else
    S_PG="$(rand_hex 24)"; S_APP="$(rand_hex 24)"
    S_MASTER="sk-$(rand_hex 24)"; S_GW="$S_MASTER"   # compose 와 같이 마스터 키를 api 키로 사용
    S_SIGN="$(rand_hex 32)"
    echo "비밀: 새로 생성했습니다(Key Vault 에만 저장, 출력하지 않음)"
  fi
}

# ---------- 공통 파라미터 ----------
build_params() {
  PARAMS=()
  local oid email key keyfile cidrs tmp
  # Graph 조회가 막힌 계정(게스트 등)을 위해 액세스 토큰의 oid·upn 클레임으로 대체한다(값은 출력하지 않는다)
  oid="${DEPLOYER_OBJECT_ID:-$(az ad signed-in-user show --query id -o tsv 2>/dev/null || true)}"
  [ -n "$oid" ] || oid="$(token_claim oid)"
  [ -n "$oid" ] || die "배포자 개체 ID 를 알 수 없습니다. DEPLOYER_OBJECT_ID 를 지정하세요"
  email="${BUDGET_EMAIL:-$(az ad signed-in-user show --query mail -o tsv 2>/dev/null || true)}"
  [ -n "$email" ] || email="$(token_claim email)"
  [ -n "$email" ] || email="$(token_claim unique_name)"
  [ -n "$email" ] || die "예산 알림 메일을 알 수 없습니다. BUDGET_EMAIL 을 지정하세요"

  keyfile="${SSH_KEY:-$HOME/.ssh/cert-demo-ollama.pub}"
  if [ ! -f "$keyfile" ]; then
    mkdir -p "$HOME/.ssh"
    ssh-keygen -t ed25519 -N '' -C 'cert-demo-ollama' -f "${keyfile%.pub}" >/dev/null
    echo "SSH 키 생성: ${keyfile%.pub} (비밀 키는 이 PC 에만 있다. VM 에는 공개 키만 간다)"
  fi
  key="$(cat "$keyfile")"

  cidrs="${ALLOW_CIDRS:-}"
  if [ "${ALLOW_MY_IP:-0}" = "1" ]; then
    local ip; ip="$(curl -fsS https://api.ipify.org 2>/dev/null || true)"
    [ -n "$ip" ] || die "공인 IP 조회 실패(ALLOW_CIDRS 로 직접 지정하세요)"
    cidrs="${cidrs:+$cidrs,}$ip/32"
  fi
  # 전체 공개 확인은 web 인그레스를 만드는 단계(apps, all)에서만 요구한다. base·env·whatif 는 막지 않는다
  if [ "${REQUIRE_INGRESS_GUARD:-0}" = "1" ] && [ -z "$cidrs" ] && [ "${ALLOW_PUBLIC:-0}" != "1" ]; then
    die "ALLOW_CIDRS(또는 ALLOW_MY_IP=1)가 비어 있습니다. AUTH_MODE=dev 웹이 인터넷 전체에 열리게 되므로 멈춥니다. 정말 전체 공개가 필요하면 ALLOW_PUBLIC=1 을 명시하세요(README 위험 절 참고)."
  fi
  if [ "${REQUIRE_INGRESS_GUARD:-0}" = "1" ] && [ -z "$cidrs" ]; then
    echo "경고: ALLOW_PUBLIC=1 — AUTH_MODE=dev 웹이 인터넷 전체에 열립니다." >&2
  fi
  tmp="$(mktemp)"; tmpfiles+=("$tmp")
  "$PY" - "$tmp" "$cidrs" <<'PY'
import json, sys
path, cidrs = sys.argv[1], sys.argv[2]
arr = [c.strip() for c in cidrs.split(",") if c.strip()]
json.dump({"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#",
           "contentVersion": "1.0.0.0",
           "parameters": {"allowedCidrs": {"value": arr}}}, open(path, "w"))
PY
  local az_conn
  az_conn="$(grep -o 'DefaultEndpointsProtocol=http;[^ ]*' "$ROOT/docker-compose.yml" | head -1 | sed 's#BlobEndpoint=http://blob:10000/#BlobEndpoint=http://blob/#')"
  [ -n "$az_conn" ] || die "docker-compose.yml 에서 Azurite 연결 문자열을 찾지 못했습니다"

  PARAMS=(
    "@$tmp"
    -p "environmentName=$ENV_NAME" "tagTeam=$TAG_TEAM" "tagWeek=$TAG_WEEK" "tagOwner=$TAG_OWNER"
    "monthlyBudget=$BUDGET_USD" "budgetContactEmail=$email"
    "ollamaSshPublicKey=$key" "ollamaVmSize=$OLLAMA_VM_SIZE" "ollamaAutoShutdownTime=$OLLAMA_AUTO_SHUTDOWN"
    "natEnabled=$NAT_ENABLED" "deployerObjectId=$oid" "imageTag=$IMAGE_TAG"
    "azuriteConnectionString=$az_conn"
    "pgAdminPassword=$S_PG" "appUserPassword=$S_APP" "litellmMasterKey=$S_MASTER"
    "aiGatewayKey=$S_GW" "authSigningKey=$S_SIGN"
  )
}

deploy_stage() {
  local stage="$1"
  load_secrets
  build_params
  log "배포 stage $stage (구독 범위, $LOCATION)"
  az deployment sub create -l "$LOCATION" -n "cert-demo-s$stage" -f "$BICEP" \
    -p "${PARAMS[@]}" "stage=$stage" --only-show-errors -o none
  echo "stage $stage 배포 완료"
}

# ---------- 조회 ----------
acr_name() { az acr list -g "$RG" --query "[0].name" -o tsv; }
acr_server() { az acr list -g "$RG" --query "[0].loginServer" -o tsv; }
web_fqdn() { az containerapp show -n web -g "$RG" --query properties.configuration.ingress.fqdn -o tsv; }
law_customer() { az monitor log-analytics workspace list -g "$RG" --query "[0].customerId" -o tsv; }

# ---------- 단계 ----------
step_providers() {
  log "① 공급자 등록 확인 (Microsoft.Logic 은 Logic App 을 쓰지 않으므로 등록하지 않는다)"
  local ns st
  for ns in Microsoft.App Microsoft.OperationalInsights Microsoft.Network Microsoft.Compute Microsoft.DBforPostgreSQL \
            Microsoft.KeyVault Microsoft.ContainerRegistry Microsoft.ManagedIdentity Microsoft.Consumption Microsoft.DevTestLab; do
    st="$(az provider show -n "$ns" --query registrationState -o tsv)"
    if [ "$st" != "Registered" ]; then
      echo "$ns: $st -> 등록"
      az provider register -n "$ns" --wait
    else
      echo "$ns: Registered"
    fi
  done
}

step_rg() {
  log "② 리소스 그룹 $RG ($LOCATION)"
  az group create -n "$RG" -l "$LOCATION" --tags team="$TAG_TEAM" week="$TAG_WEEK" owner="$TAG_OWNER" profile=demo -o none
}

step_base() {
  log "③ 1단계 배포: ID·로그·네트워크·ACR·Key Vault·PostgreSQL·Ollama VM (비밀은 여기서 생성되어 Key Vault 에 저장)"
  deploy_stage 1
}

step_secrets() {
  log "④ Key Vault 비밀 확인(이름만 출력)"
  local kv; kv="$(kv_name)"; [ -n "$kv" ] || die "Key Vault 가 없습니다. base 단계를 먼저 실행하세요"
  az keyvault secret list --vault-name "$kv" --query "[].name" -o tsv | sort
  local cnt; cnt="$(az keyvault secret list --vault-name "$kv" --query "length(@)" -o tsv)"
  [ "$cnt" -ge 7 ] || die "비밀이 7개 미만입니다($cnt). 역할 전파 대기 후 재시도하거나 base 를 다시 실행하세요"
}

step_images() {
  log "⑤ 이미지 빌드·push (api·web·migrate). 로컬 Docker 사용, 한 번에 하나씩"
  need docker
  local acr srv; acr="$(acr_name)"; srv="$(acr_server)"
  az acr login -n "$acr" --only-show-errors >/dev/null
  cd "$ROOT"
  docker build --target api --build-context agent=./agent -t "$srv/cert-tracker/api:$IMAGE_TAG" api
  docker push "$srv/cert-tracker/api:$IMAGE_TAG"
  docker build --target migrate -t cert-demo-migrate-base api
  local ctx; ctx="$(mktemp -d)"; tmpfiles+=("$ctx")
  cp -r db seed "$ctx/"; cp infra/demo/migrate.Dockerfile "$ctx/Dockerfile"
  docker build --build-arg BASE=cert-demo-migrate-base -t "$srv/cert-tracker/migrate:$IMAGE_TAG" "$ctx"
  docker push "$srv/cert-tracker/migrate:$IMAGE_TAG"
  docker build -t "$srv/cert-tracker/web:$IMAGE_TAG" web
  docker push "$srv/cert-tracker/web:$IMAGE_TAG"
  az acr repository list -n "$acr" -o tsv
}

step_env() {
  log "⑥-a 2단계 배포: Container Apps 환경 + Job(migrate·embed·smoke)"
  ensure_extensions
  deploy_stage 2
}

# Job 실행 후 완료 대기. 실패하면 Log Analytics 에서 로그를 보여 주고 1 반환
run_job() {
  local job="$1" timeout_s="${2:-1800}" exec status waited=0
  ensure_extensions
  exec="$(az containerapp job start -n "$job" -g "$RG" --query name -o tsv)"
  echo "$job 실행: $exec"
  while :; do
    status="$(az containerapp job execution show -n "$job" -g "$RG" --job-execution-name "$exec" --query properties.status -o tsv 2>/dev/null || echo Unknown)"
    case "$status" in
      Succeeded) echo "$job: Succeeded"; job_logs "$exec" || true; return 0 ;;
      Failed|Stopped|Degraded) echo "$job: $status" >&2; job_logs "$exec" || true; return 1 ;;
    esac
    [ "$waited" -lt "$timeout_s" ] || { echo "$job: 시간 초과($timeout_s 초), 마지막 상태 $status" >&2; return 1; }
    sleep 15; waited=$((waited + 15))
  done
}

job_logs() {
  local exec="$1" cid out i
  cid="$(law_customer)"
  for i in 1 2 3 4; do   # 로그 수집 지연(수 분) 대비
    out="$(az monitor log-analytics query -w "$cid" --only-show-errors -o tsv \
      --analytics-query "ContainerAppConsoleLogs_CL | where ContainerGroupName_s startswith '$exec' | order by TimeGenerated asc | project Log_s" 2>/dev/null || true)"
    if [ -n "$out" ]; then printf '%s\n' "$out" | tail -n 60; return 0; fi
    sleep 45
  done
  echo "(로그가 아직 수집되지 않았습니다. 포털 > job-migrate > 실행 기록 > 로그 보기)"
}

step_migrate() {
  log "⑦ 마이그레이션·시드 Job (alembic -> 시드 -> litellm DB, app_user 권한 점검)"
  run_job job-migrate 1800
}

step_apps() {
  log "⑥-b 3단계 배포: blob·ai-gateway·api·web"
  deploy_stage 3
  echo "web: https://$(web_fqdn)"
}

step_ollama_wait() {
  log "Ollama VM 부트스트랩 대기 (run-command 로 확인, 최대 약 40분)"
  local vm i out
  vm="$(az vm list -g "$RG" --query "[0].name" -o tsv)"; [ -n "$vm" ] || die "VM 이 없습니다"
  for i in $(seq 1 40); do
    out="$(az vm run-command invoke -g "$RG" -n "$vm" --command-id RunShellScript \
      --scripts 'if [ -f /var/lib/ollama-bootstrap.done ]; then echo BOOTSTRAP_DONE; ollama list; else echo BOOTSTRAP_PENDING; tail -n 3 /var/log/ollama-bootstrap.log 2>/dev/null; fi' \
      --query "value[0].message" -o tsv 2>/dev/null || true)"
    if printf '%s' "$out" | grep -q BOOTSTRAP_DONE; then printf '%s\n' "$out"; return 0; fi
    printf '[%s/40] 대기: %s\n' "$i" "$(printf '%s' "$out" | tail -n 1)"
    sleep 30
  done
  die "VM 부트스트랩이 끝나지 않았습니다. 'az vm run-command invoke ... tail /var/log/ollama-bootstrap.log' 로 확인하세요"
}

step_embed() {
  log "⑧ 임베딩 적재 Job (데모전자 d001 + 타사산업 e001, embed 별칭 -> CPU 라서 오래 걸릴 수 있음)"
  run_job job-embed 3600
}

# JSON 필드 추출: json_get '<json>' '<python 표현식, d 가 파싱 결과>'
json_get() { printf '%s' "$1" | "$PY" -c "import sys,json;d=json.load(sys.stdin);print($2)"; }

login() { # $1=base url $2=email -> 토큰
  local r
  r="$(curl -fsS -X POST "$1/api/v1/auth/dev-login" -H 'Content-Type: application/json' -d "{\"email\":\"$2\"}")" || return 1
  json_get "$r" "d['access_token']"
}

check_progress() { # base token code expect_pct expect_gap
  local r pct gap
  r="$(curl -fsS "$1/api/v1/targets/$3/progress" -H "Authorization: Bearer $2")" || { echo "FAIL $3: 조회 실패"; return 1; }
  pct="$(json_get "$r" "d['progress_pct']")"; gap="$(json_get "$r" "d['gap_count']")"
  if "$PY" -c "import sys;sys.exit(0 if abs(float('$pct')-float('$4'))<0.05 and int(float('$gap'))==int('$5') else 1)"; then
    echo "OK   $3 진척 $pct% 갭 $gap (기준 $4% / $5)"
  else
    echo "FAIL $3 진척 $pct% 갭 $gap (기준 $4% / $5) — 시드·테스트를 고치지 말고 원인을 보고할 것"; return 1
  fi
}

step_smoke() {
  log "⑨ 스모크"
  local base token rc=0
  base="https://$(web_fqdn)"
  echo "web: $base"
  curl -fsS -o /dev/null -w 'web / -> HTTP %{http_code}\n' "$base/" || rc=1
  # api 는 내부 전용이라 /healthz 를 밖에서 직접 부를 수 없다. web 프록시 경유 로그인(api + DB 도달)으로 대신한다.
  token="$(login "$base" "$DEMO_ORG_ADMIN")" || { echo "FAIL dev-login(web -> api -> DB)"; return 1; }
  echo "OK   dev-login (web -> api -> DB), 토큰은 출력하지 않음"
  check_progress "$base" "$token" T-IS2000-SL2 20.8 42 || rc=1
  check_progress "$base" "$token" T-SDLA 38.3 29 || rc=1
  echo "참고: 0.0%/54(T-IS3000-SL2)는 시드가 아니라 시나리오 S1 에서 새 목표를 등록하면 생긴다."
  # 회사 격리: 다른 회사 관리자는 데모전자 목표를 볼 수 없어야 한다
  local t2 code
  t2="$(login "$base" "$OTHER_ORG_ADMIN")" || { echo "FAIL 타사 로그인"; return 1; }
  code="$(curl -s -o /dev/null -w '%{http_code}' "$base/api/v1/targets/T-IS2000-SL2/progress" -H "Authorization: Bearer $t2")"
  if [ "$code" = "404" ] || [ "$code" = "403" ]; then echo "OK   회사 격리: 타사 계정이 T-IS2000-SL2 조회 -> HTTP $code"; else echo "FAIL 회사 격리: HTTP $code"; rc=1; fi

  log "게이트웨이 별칭 3종 (job-smoke: chat-small·chat-large·embed)"
  run_job job-smoke 900 || rc=1

  log "코파일럿 질문 1건 (CPU 라 최대 약 3분)"
  # 이전 파싱 실패의 원인 후보(코드 근거): 서버 형식은 정상이라 grep 패턴이 아니라 "본문이 비었거나 HTTP 오류 JSON"이었다.
  # 한글 질문을 -d 인자로 넘기면(Git Bash + curl.exe) 인코딩이 깨져 422 가 될 수 있고, -sS 는 상태 코드를 숨겼다.
  # 그래서 (1) 질문 JSON 을 ASCII(\uXXXX)로 만들어 파일로 보내고 (2) 본문을 파일에 받아 (3) HTTP 코드와 함께
  # infra/scripts/sse_check.py 로 파싱한다(CRLF·공백 없는 필드·오류 본문까지 처리).
  local sess sid hdr body qfile http
  sess="$(curl -fsS -X POST "$base/api/v1/copilot/sessions" -H "Authorization: Bearer $token" -H 'Content-Type: application/json' -d '{}')" || { echo "FAIL 세션 생성"; return 1; }
  sid="$(json_get "$sess" "d.get('session_id') or d.get('id')")"
  hdr="$(mktemp)"; body="$(mktemp)"; qfile="$(mktemp)"; tmpfiles+=("$hdr" "$body" "$qfile")
  "$PY" -c "import json;print(json.dumps({'question':'T-IS2000-SL2의 진척률과 갭 수를 알려줘.'}))" > "$qfile"   # ensure_ascii 기본값 = ASCII
  http="$(curl -sS -N --max-time 200 -D "$hdr" -o "$body" -w '%{http_code}' -X POST "$base/api/v1/copilot/sessions/$sid/messages" \
    -H "Authorization: Bearer $token" -H 'Content-Type: application/json' -H 'Accept: text/event-stream' \
    --data-binary "@$qfile" || true)"
  echo "X-Request-Id: $(grep -i '^x-request-id' "$hdr" | tr -d '\r' | cut -d' ' -f2) (ops-evidence.md 의 로그 추적에 사용)"
  if "$PY" "$ROOT/infra/scripts/sse_check.py" "$body" --http-code "${http:-000}"; then :; else
    echo "코파일럿 실패. 선택지는 README 의 'CPU 타임아웃 선택지'"; rc=1
  fi
  return "$rc"
}

step_urls() {
  log "⑩ 접속 정보"
  echo "web URL : https://$(web_fqdn)"
  echo "로그인   : 이메일만 입력(예: $DEMO_ORG_ADMIN). 가상 시드 데이터 전용, 발표 뒤 teardown.sh"
  echo "RG      : $RG"
  echo "KeyVault: $(kv_name)"
  echo "VM      : $(az vm list -g "$RG" --query "[0].name" -o tsv)"
  echo "Log Analytics workspace customerId: $(law_customer)"
}

step_whatif() {
  log "what-if (읽기 전용, stage ${STAGE:-3})"
  S_PG="whatif-placeholder-pg"; S_APP="whatif-placeholder-app"; S_MASTER="sk-whatif-placeholder"; S_GW="$S_MASTER"; S_SIGN="whatif-placeholder-signing-key-0123456789abcdef"
  build_params
  az deployment sub what-if -l "$LOCATION" -n "cert-demo-whatif" -f "$BICEP" -p "${PARAMS[@]}" "stage=${STAGE:-3}" \
    --no-pretty-print --only-show-errors -o json | "$PY" -c "
import sys, json, collections
d = json.load(sys.stdin)
chg = collections.Counter(c['changeType'] for c in d.get('changes', []))
typ = collections.Counter()
for c in d.get('changes', []):
    parts = c['resourceId'].split('/providers/')
    typ[('/'.join(parts[-1].split('/')[0:2]) if len(parts) > 1 else 'resourceGroup')] += 1
print(dict(chg), sum(chg.values()), '개 변경')
for k, v in sorted(typ.items()):
    print('  ', k, v)
print('오류:', d.get('error'))
"
}

usage() { sed -n '2,12p' "$0"; }

main() {
  need az; [ -n "$PY" ] || die "python 이 필요합니다"
  case "${1:-}" in
    providers) step_providers ;;
    rg) step_rg ;;
    base) step_base ;;
    secrets) step_secrets ;;
    images) step_images ;;
    env) step_env ;;
    migrate) step_migrate ;;
    apps) REQUIRE_INGRESS_GUARD=1; step_apps ;;
    ollama-wait) step_ollama_wait ;;
    embed) step_embed ;;
    smoke) step_smoke ;;
    urls) step_urls ;;
    whatif) step_whatif ;;
    all)
      REQUIRE_INGRESS_GUARD=1   # 앞 단계를 만들기 전에 먼저 멈추도록 처음부터 요구
      step_providers; step_rg; step_base; step_secrets; step_images; step_env
      step_migrate; step_apps; step_ollama_wait; step_embed; step_smoke; step_urls ;;
    *) usage; exit 2 ;;
  esac
}
main "$@"
