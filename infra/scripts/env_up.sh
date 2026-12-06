#!/usr/bin/env bash
# 데모 환경 켜기(사람이 실행, Git Bash). 순서: DB 시작 -> GPU VM 시작 -> api·ai-gateway 최소 복제본 1 -> 모델 적재 확인(job-smoke) -> HTTP 스모크
# 사용: infra/scripts/env_up.sh <리소스그룹>      (또는 AZURE_RESOURCE_GROUP=rg-... 환경 변수)
#       전제: az login 이 되어 있고 containerapp 확장이 있다. 상태를 바꾸는 명령(start·update)을 실행한다 — 사람이 확인하고 돌린다.
# 실행해 보지 못한 스크립트다(표준 구성이 한 번도 배포되지 않았다). 첫 실행에서 명령 옵션·대기 시간이 어긋날 수 있다.
#   확인 안 된 것: `az postgres flexible-server start/show` 의 출력 필드, VM 시작 뒤 Ollama·모델 적재에 걸리는 시간(재시도 횟수는 추정),
#   ai-gateway 가 최소 0 에서 첫 요청으로 깨어나는 시간, `az containerapp update --min-replicas` 의 리비전 동작.
# 안전장치: 리소스 그룹이 이 프로젝트 것인지 태그(azd-env-name·team·week·owner)로 확인하고, 이름이 rg- 로 시작하지 않으면 멈춘다.
#   각 단계가 실패하면 즉시 멈춘다(set -e). 부분 상태는 env_down.sh 로 정리하거나 포털에서 확인한다.
set -euo pipefail
unset JOB_ARGS JOB_SET_ENV   # 환경에 남은 값이 run_job.sh 로 새지 않게
export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'   # Git Bash 가 /subscriptions/... 같은 인자를 윈도 경로로 바꾸지 않게
export AZURE_CORE_OUTPUT=none PYTHONIOENCODING=utf-8  # cp949 콘솔에서 az 출력이 끊기는 문제 회피. 값은 -o tsv 로만 읽는다

RG="${1:-${AZURE_RESOURCE_GROUP:-}}"
[ -n "$RG" ] || { echo "사용: $0 <리소스그룹>  (또는 AZURE_RESOURCE_GROUP)" >&2; exit 2; }
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ---- 0. 엉뚱한 그룹 방지 ----
case "$RG" in rg-*) ;; *) echo "중지: 리소스 그룹 이름이 rg- 로 시작하지 않는다($RG)" >&2; exit 2 ;; esac
tag() { az group show -n "$RG" --query "tags.\"$1\"" -o tsv; }
for t in azd-env-name team week owner; do
  [ -n "$(tag "$t")" ] || { echo "중지: $RG 에 태그 $t 가 없다 — 이 프로젝트의 그룹이 아닐 수 있다" >&2; exit 2; }
done
[ "$RG" = "rg-$(tag azd-env-name)" ] || { echo "중지: 태그 azd-env-name 과 그룹 이름이 맞지 않는다" >&2; exit 2; }
echo "그룹 $RG (환경 $(tag azd-env-name), team=$(tag team) week=$(tag week))"

# 그룹 안에서 정확히 1개일 때만 쓴다
one() { # 설명 목록
  local n; n="$(printf '%s\n' "$2" | grep -c . || true)"
  [ "$n" = "1" ] || { echo "중지: $1 가 1개가 아니다($n)" >&2; exit 2; }
  printf '%s\n' "$2"
}
PG="$(one 'PostgreSQL 서버' "$(az postgres flexible-server list -g "$RG" --query "[].name" -o tsv)")"
VM="$(one 'Ollama VM' "$(az vm list -g "$RG" --query "[?starts_with(name,'vm-ollama-')].name" -o tsv)")"

# ---- 1. DB 시작 ----
state="$(az postgres flexible-server show -g "$RG" -n "$PG" --query state -o tsv)"
echo "1/5 DB $PG 상태: $state"
if [ "$state" != "Ready" ]; then
  az postgres flexible-server start -g "$RG" -n "$PG" -o none   # 완료까지 기다린다(--no-wait 없음)
  state="$(az postgres flexible-server show -g "$RG" -n "$PG" --query state -o tsv)"
  [ "$state" = "Ready" ] || { echo "중지: DB 가 Ready 가 아니다($state)" >&2; exit 1; }
fi

# ---- 2. VM 시작 ----
echo "2/5 VM $VM 시작"
az vm start -g "$RG" -n "$VM" -o none
power="$(az vm get-instance-view -g "$RG" -n "$VM" --query "instanceView.statuses[?starts_with(code,'PowerState/')].code | [0]" -o tsv)"
[ "$power" = "PowerState/running" ] || { echo "중지: VM 이 running 이 아니다($power)" >&2; exit 1; }

# ---- 3. 앱 최소 복제본 1 (smoke 전에: ai-gateway 가 0 에서 깨어나는 시간이 smoke 실패로 보이지 않게) ----
echo "3/5 api·ai-gateway 최소 복제본 1"
for app in ai-gateway api; do
  az containerapp update -g "$RG" -n "$app" --min-replicas 1 --only-show-errors -o none
done

# ---- 4. Ollama·모델 적재 확인: VM 은 사설망이라 직접 못 본다 -> job-smoke(게이트웨이 별칭 3종 호출)로 확인 ----
# VM 부팅·Ollama 기동·모델 적재(keep_alive 30m 가 지나 내려갔으면 다시 적재)에 시간이 걸려 첫 시도는 실패할 수 있다. 3번까지 다시 한다(횟수는 추정)
echo "4/5 모델 확인(job-smoke, 별칭 chat-small·chat-large·embed)"
ok=0
for i in 1 2 3; do
  if bash "$HERE/run_job.sh" "$RG" job-smoke "" 900; then ok=1; break; fi
  echo "job-smoke 실패($i/3) — 60초 뒤 다시"; sleep 60
done
[ "$ok" = "1" ] || { echo "중지: 모델 확인 실패. VM 의 /var/log/ollama-bootstrap.log, Job 로그를 확인(송신 차단 뒤 모델이 없으면 bootstrapEgress=true 로 다시 배포)" >&2; exit 1; }

# ---- 5. HTTP 스모크 ----
echo "5/5 HTTP 스모크"
API="https://$(az containerapp show -g "$RG" -n api --query properties.configuration.ingress.fqdn -o tsv)"
WEB="https://$(az containerapp show -g "$RG" -n web --query properties.configuration.ingress.fqdn -o tsv)"
bash "$HERE/smoke_http.sh" "$API" "$WEB"
echo "켜기 완료: $WEB"
echo "끝나면 infra/scripts/env_down.sh $RG"
