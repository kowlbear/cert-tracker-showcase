#!/bin/sh
# 배포 후 DB 수치 확인 Job 본문(읽기 전용). 기준: T-IS2000-SL2 20.8%·갭 42, T-SDLA 38.3%·갭 29 (demo_seed 기준, 바꾸지 않는다).
# demo 회사(00000000-0000-0000-0000-00000000d001)로 좁혀 읽는다(파일럿 시드와 섞이지 않게).
# v_target_progress 는 security_invoker 뷰라 소유자(마이그레이션 ID)로 읽으면 두 회사 시드가 모두 보인다.
# 미검증: 실제 Azure 에서 돌려 보지 못했다.
set -eu
PGPASSWORD="$(python - <<'PY'
import json, os, urllib.parse, urllib.request
q = urllib.parse.urlencode({"resource": "https://ossrdbms-aad.database.windows.net",
                            "api-version": "2019-08-01", "client_id": os.environ["AZURE_CLIENT_ID"]})
req = urllib.request.Request(os.environ["IDENTITY_ENDPOINT"] + "?" + q,
                             headers={"X-IDENTITY-HEADER": os.environ["IDENTITY_HEADER"]})
print(json.load(urllib.request.urlopen(req, timeout=30))["access_token"])
PY
)"
export PGPASSWORD
PSQL="psql -X -q -v ON_ERROR_STOP=1 -tA"

fail=0
check() { # 목표코드 기대진척 기대갭
  got="$($PSQL -F ' ' -c "select progress_pct, gap_count from v_target_progress where organization_id = '00000000-0000-0000-0000-00000000d001' and target_code = '$1'")"
  if [ "$got" = "$2 $3" ] || [ "$(echo "$got" | awk -v p="$2" -v g="$3" '{ print (($1-p<0.05 && p-$1<0.05) && $2==g) ? "ok" : "no" }')" = "ok" ]; then
    echo "OK   $1 진척 $2% 갭 $3 (조회: $got)"
  else
    echo "FAIL $1 기대 $2% / $3, 조회: ${got:-없음} — 시드·테스트를 고치지 말고 원인을 보고할 것"; fail=1
  fi
}
check T-IS2000-SL2 20.8 42
check T-SDLA 38.3 29
[ "$fail" = 0 ] || exit 1
echo "verify: done"
