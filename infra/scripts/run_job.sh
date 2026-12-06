#!/usr/bin/env bash
# Container Apps Job 을 시작하고 끝날 때까지 기다린다(배포 워크플로 공용). 이미 로그인된 az 가 필요하다.
# 사용: run_job.sh <리소스그룹> <Job 이름> [이미지] [제한시간(초, 기본 1800)]
# 컨테이너 인자: 기본은 Job 템플릿의 command·args 그대로. 환경 변수 JOB_ARGS(공백으로 구분, 영숫자·`-_.:=/` 만)가 있으면
# `az containerapp job start --args ...` 로 넘긴다(예: JOB_ARGS="--org 00000000-0000-0000-0000-00000000f001" 로 job-embed). `--args` 는 템플릿의 args 를 대체한다.
# 평가·파일럿 시드 Job 은 인자가 필요 없다(모드가 Job 환경 변수로 고정).
# JOB_SET_ENV(공백 구분 KEY=VALUE, 영숫자·`_.:=/-` 만, 이름은 EVAL_GIT_COMMIT·EVAL_RUNS 만 허용)가 있으면 이미지를 바꿀 때 `--set-env-vars` 로 Job 환경 변수를 더하거나 바꾼다(기존 변수는 그대로, 문서 확인).
#   예: JOB_SET_ENV="EVAL_GIT_COMMIT=$TAG" run_job.sh ... job-eval <평가 이미지>  — 리포트에 평가 이미지(커밋 SHA 태그)가 남게 한다.
# 이미지가 있으면 먼저 `az containerapp job update --image` 로 바꾼다. 실패(Failed·Stopped·시간 초과) 시 종료 코드 1.
# 미검증: 실제 Azure 에서 돌려 보지 못했다(az containerapp 확장 동작·execution 상태 값·`--args` 의 대체 동작). `--args` 옵션 존재는 Microsoft Learn 의 az containerapp job start 문서로 확인했다.
set -euo pipefail
RG="$1"; JOB="$2"; IMAGE="${3:-}"; TIMEOUT="${4:-1800}"

UPDATE_ENV=()
if [ -n "${JOB_SET_ENV:-}" ]; then
  case "$JOB_SET_ENV" in *[!A-Za-z0-9\ _.:=/-]*) echo "::error::JOB_SET_ENV 에 허용되지 않는 문자" >&2; exit 2 ;; esac
  read -r -a _se <<< "$JOB_SET_ENV"
  # 안전 관련 이름(DB_*·APP_ENV·EVAL_ALLOW_ENV 등)을 시작 때 바꾸지 못하게 허용 목록만 통과시킨다
  for kv in "${_se[@]}"; do
    case "${kv%%=*}" in EVAL_GIT_COMMIT|EVAL_RUNS) ;; *) echo "::error::JOB_SET_ENV 에 허용되지 않는 이름(${kv%%=*}) — 허용: EVAL_GIT_COMMIT, EVAL_RUNS" >&2; exit 2 ;; esac
  done
  UPDATE_ENV=(--set-env-vars "${_se[@]}")
fi
if [ -n "$IMAGE" ]; then
  az containerapp job update -g "$RG" -n "$JOB" --image "$IMAGE" "${UPDATE_ENV[@]}" --only-show-errors -o none
elif [ "${#UPDATE_ENV[@]}" -gt 0 ]; then
  az containerapp job update -g "$RG" -n "$JOB" "${UPDATE_ENV[@]}" --only-show-errors -o none
fi
START_ARGS=()
if [ -n "${JOB_ARGS:-}" ]; then
  case "$JOB_ARGS" in *[!A-Za-z0-9\ _.:=/-]*) echo "::error::JOB_ARGS 에 허용되지 않는 문자" >&2; exit 2 ;; esac
  read -r -a _ja <<< "$JOB_ARGS"
  START_ARGS=(--args "${_ja[@]}")
fi
EXEC="$(az containerapp job start -g "$RG" -n "$JOB" "${START_ARGS[@]}" --query name -o tsv)"
echo "$JOB 실행: $EXEC"
waited=0
while :; do
  status="$(az containerapp job execution show -g "$RG" -n "$JOB" --job-execution-name "$EXEC" --query properties.status -o tsv 2>/dev/null || echo Unknown)"
  case "$status" in
    Succeeded) echo "$JOB: Succeeded"; exit 0 ;;
    Failed|Stopped|Degraded) echo "::error::$JOB: $status (로그: 포털 > $JOB > 실행 기록, 또는 Log Analytics ContainerAppConsoleLogs_CL)" >&2; exit 1 ;;
  esac
  if [ "$waited" -ge "$TIMEOUT" ]; then echo "::error::$JOB: 시간 초과($TIMEOUT 초), 마지막 상태 $status" >&2; exit 1; fi
  sleep 15; waited=$((waited + 15))
done
