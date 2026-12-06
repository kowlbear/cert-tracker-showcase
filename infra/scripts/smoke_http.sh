#!/usr/bin/env bash
# 배포 후 HTTP 스모크: api /healthz, web /. (게이트웨이 별칭·DB 수치는 워크플로가 job-smoke·job-verify 로 확인)
# 사용: smoke_http.sh <API_URL> <WEB_URL>      미검증: 실제 서비스에 대해 돌려 보지 못했다.
set -euo pipefail
API="${1%/}"; WEB="${2%/}"
retry() { # url 이름
  local i code
  for i in 1 2 3 4 5 6 7 8 9 10; do
    code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 20 "$1" || echo 000)"
    if [ "$code" = "200" ]; then echo "OK   $2 -> HTTP 200"; return 0; fi
    echo "대기 $i/10: $2 -> HTTP $code"; sleep 15
  done
  echo "::error::FAIL $2 -> HTTP $code" >&2; return 1
}
rc=0
retry "$API/healthz" "api /healthz" || rc=1
retry "$WEB/" "web /" || rc=1
exit "$rc"
