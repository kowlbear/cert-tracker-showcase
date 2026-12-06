#!/usr/bin/env bash
# 데모 환경 끄기(사람이 실행, Git Bash). 컴퓨트만 끈다(리소스 그룹·데이터는 남김). 순서(켜기의 역순):
#   api·ai-gateway 최소 복제본 0 -> GPU VM 할당 해제 -> PostgreSQL 중지
# 사용: infra/scripts/env_down.sh <리소스그룹>      (또는 AZURE_RESOURCE_GROUP)
# 실행해 보지 못한 스크립트다(표준 구성이 한 번도 배포되지 않았다). 상태를 바꾸는 명령을 실행한다 — 사람이 확인하고 돌린다.
#   확인 안 된 것: `az postgres flexible-server stop` 의 출력·소요 시간, `--min-replicas 0` 뒤 리비전 동작.
# 중지한 PostgreSQL 은 7일 뒤 자동으로 다시 시작된다(Azure 동작, ADR-013). 템플릿의 자정 자동 끄기(`autoOff`)가 그것을 다시 끈다.
#   그래도 다음 데모까지 2주 넘게 비면 전체 삭제(azd down --purge)를 고려한다(sdd/05_operate/01_runbooks/standard_deploy_recommendation.md 2장).
# 안전장치와 Git Bash 처리는 env_up.sh 와 같다. 이미 꺼진 것은 건너뛴다. 단계가 실패하면 멈춘다(set -e) — 다시 실행하면 이어서 끈다.
set -euo pipefail
export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'
export AZURE_CORE_OUTPUT=none PYTHONIOENCODING=utf-8

RG="${1:-${AZURE_RESOURCE_GROUP:-}}"
[ -n "$RG" ] || { echo "사용: $0 <리소스그룹>  (또는 AZURE_RESOURCE_GROUP)" >&2; exit 2; }

case "$RG" in rg-*) ;; *) echo "중지: 리소스 그룹 이름이 rg- 로 시작하지 않는다($RG)" >&2; exit 2 ;; esac
tag() { az group show -n "$RG" --query "tags.\"$1\"" -o tsv; }
for t in azd-env-name team week owner; do
  [ -n "$(tag "$t")" ] || { echo "중지: $RG 에 태그 $t 가 없다 — 이 프로젝트의 그룹이 아닐 수 있다" >&2; exit 2; }
done
[ "$RG" = "rg-$(tag azd-env-name)" ] || { echo "중지: 태그 azd-env-name 과 그룹 이름이 맞지 않는다" >&2; exit 2; }
echo "그룹 $RG (환경 $(tag azd-env-name))"

one() {
  local n; n="$(printf '%s\n' "$2" | grep -c . || true)"
  [ "$n" = "1" ] || { echo "중지: $1 가 1개가 아니다($n)" >&2; exit 2; }
  printf '%s\n' "$2"
}
PG="$(one 'PostgreSQL 서버' "$(az postgres flexible-server list -g "$RG" --query "[].name" -o tsv)")"
VM="$(one 'Ollama VM' "$(az vm list -g "$RG" --query "[?starts_with(name,'vm-ollama-')].name" -o tsv)")"

echo "1/3 api·ai-gateway 최소 복제본 0"
for app in api ai-gateway; do
  az containerapp update -g "$RG" -n "$app" --min-replicas 0 --only-show-errors -o none
done

echo "2/3 VM $VM 할당 해제(중지만으로는 컴퓨트 요금이 계속 나간다 — deallocate)"
power="$(az vm get-instance-view -g "$RG" -n "$VM" --query "instanceView.statuses[?starts_with(code,'PowerState/')].code | [0]" -o tsv)"
if [ "$power" != "PowerState/deallocated" ]; then
  az vm deallocate -g "$RG" -n "$VM" -o none
fi
power="$(az vm get-instance-view -g "$RG" -n "$VM" --query "instanceView.statuses[?starts_with(code,'PowerState/')].code | [0]" -o tsv)"
[ "$power" = "PowerState/deallocated" ] || { echo "중지: VM 이 deallocated 가 아니다($power)" >&2; exit 1; }

echo "3/3 PostgreSQL $PG 중지"
state="$(az postgres flexible-server show -g "$RG" -n "$PG" --query state -o tsv)"
if [ "$state" = "Ready" ]; then
  az postgres flexible-server stop -g "$RG" -n "$PG" -o none
fi
state="$(az postgres flexible-server show -g "$RG" -n "$PG" --query state -o tsv)"
[ "$state" = "Stopped" ] || { echo "중지: DB 가 Stopped 가 아니다($state)" >&2; exit 1; }
echo "끄기 완료: VM=deallocated, DB=Stopped, 복제본 0. (디스크·저장소·private endpoint·ACR 은 계속 과금)"
