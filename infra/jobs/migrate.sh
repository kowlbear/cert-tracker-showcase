#!/bin/sh
# 표준 인프라 마이그레이션 Job 본문(관리형 PostgreSQL + Entra 인증). 재실행 안전. 비밀은 출력하지 않는다.
# 실행 ID = 마이그레이션 ID(DB Entra 관리자). 비밀번호 대신 관리 ID 토큰을 PGPASSWORD 로 쓴다.
# 환경: PGHOST PGUSER PGDATABASE AZURE_CLIENT_ID API_IDENTITY_NAME EMBED_IDENTITY_NAME EVAL_IDENTITY_NAME DB_SQL_DIR SEED_PILOT (+ MIGRATE_MODE, EVAL_DATABASE)
# 미검증: 실제 Azure 에서 돌려 보지 못했다(토큰 엔드포인트·pgaadauth_create_principal·역할 멤버십).
# api ID 가 app_user 로 동작하는 방식(멤버십 vs 연결 후 SET ROLE)은 B3 에서 확정한다.
set -eu

# Container Apps 관리 ID 토큰(IDENTITY_ENDPOINT·IDENTITY_HEADER 는 플랫폼이 주입). psql 이미지에 curl 이 없어 python 으로 호출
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
PSQL="psql -X -q -v ON_ERROR_STOP=1"

# ---- 모드(Job 정의의 환경 변수로 고정, 시작 때 덮어쓰지 않는다. 기본 main = 아래 전체 마이그레이션) ----
# pilot   : 파일럿 목업 회사 시드를 tracker DB 에 적재(데모 시드가 먼저 있어야 하며 seed.sh 가 보장). 재실행 안전(seed.sh 가 이미 있으면 건너뜀)
# eval-db : 평가 전용 DB 를 지우고 다시 만들어 마이그레이션 + 데모 시드(로컬 하네스 harness.py eval 의 EVAL_SCRIPT 와 같은 순서). 임베딩은 job-eval(api ID)이 한다
case "${MIGRATE_MODE:-main}" in
  main) ;;
  pilot)
    # job-migrate 가 먼저 돌아 스키마·app_user 가 있어야 한다
    [ "$($PSQL -tA -c "select to_regclass('public.organization') is not null")" = "t" ] || { echo "migrate(pilot): tracker 스키마 없음 — job-migrate 를 먼저 실행" >&2; exit 1; }
    sh /kit/db/seed.sh pilot
    echo "migrate(pilot): done"
    exit 0 ;;
  eval-db)
    # 이름: tracker_eval 또는 tracker_eval_<소문자·숫자·밑줄>. api/app/eval/dbname.py 의 규칙(정규식 ^tracker_eval(_[a-z0-9_]{1,40})?$)을 이 셸 검사가
    # 같게 옮긴 것이지만 같은 파일을 읽는 것은 아니다(마이그레이션 이미지에 앱 코드 경로가 없음) — 규칙이 바뀌면 여기도 맞춘다.
    # 공용 tracker·litellm 을 지우지 않게 막는다. 먼저 허용 문자 밖을 거부하고 길이를 본다.
    case "${EVAL_DATABASE:-}" in
      ""|*[!a-z0-9_]*) echo "migrate(eval-db): EVAL_DATABASE 에 허용되지 않는 문자(소문자·숫자·밑줄만)" >&2; exit 2 ;;
    esac
    case "$EVAL_DATABASE" in
      tracker_eval) ;;
      tracker_eval_?*) [ "${#EVAL_DATABASE}" -le 53 ] || { echo "migrate(eval-db): 이름이 너무 길다(접미사 40자 이하)" >&2; exit 2; } ;;
      *) echo "migrate(eval-db): EVAL_DATABASE 가 허용 이름이 아님" >&2; exit 2 ;;
    esac
    [ "$($PSQL -tA -d postgres -c "select count(*) from pg_roles where rolname = 'app_user'")" = "1" ] || { echo "migrate(eval-db): app_user 없음 — job-migrate 를 먼저 실행" >&2; exit 1; }
    # 실행 중인 평가 연결이 있어도 지울 수 있게 FORCE(PostgreSQL 13+). 대상은 평가 전용 DB 뿐
    $PSQL -d postgres -c "DROP DATABASE IF EXISTS \"$EVAL_DATABASE\" WITH (FORCE)" -c "CREATE DATABASE \"$EVAL_DATABASE\""
    export PGDATABASE="$EVAL_DATABASE"
    alembic upgrade head > /dev/null
    sh /kit/db/seed.sh demo
    echo "migrate(eval-db): $EVAL_DATABASE ready"
    exit 0 ;;
  *) echo "migrate: unknown MIGRATE_MODE" >&2; exit 2 ;;
esac

# app_user: 로그인 없는 역할(앱 ID 가 멤버십으로 사용). schema.sql 의 로컬 비밀번호 분기를 건너뛰게 먼저 만든다
$PSQL -c "do \$\$ begin if not exists (select 1 from pg_roles where rolname='app_user') then create role app_user nologin; end if; end \$\$"

# api·embed ID 를 DB 역할로 만들고 app_user 권한만 준다(관리자 권한 없음)
for ident in "$API_IDENTITY_NAME" "$EMBED_IDENTITY_NAME" "${EVAL_IDENTITY_NAME:-}"; do
  [ -n "$ident" ] || continue
  # pgaadauth_create_principal 은 postgres 데이터베이스 연결에서 호출한다(미검증: 어느 DB 에서 호출 가능한지 실환경 확인 필요)
  $PSQL -d postgres -v ident="$ident" <<'SQL'
select format('select * from pgaadauth_create_principal(%L, false, false)', :'ident')
 where not exists (select 1 from pg_roles where rolname = :'ident') \gexec
SQL
  # 권한 부여(역할은 클러스터 전체라 기본 DB 연결에서 한다)
  $PSQL -v ident="$ident" <<'SQL'
select format('grant app_user to %I', :'ident') \gexec
SQL
  echo "migrate: role ready for $ident"
done

alembic upgrade head
sh /kit/db/seed.sh all

# 권한 구조 점검(RLS 전제): app_user 는 슈퍼유저·테이블 소유자가 아니어야 한다. 어긋나면 Job 실패
[ "$($PSQL -tA -c "select rolsuper from pg_roles where rolname = 'app_user'")" = "f" ] || { echo "migrate: app_user must not be superuser" >&2; exit 1; }
[ "$($PSQL -tA -c "select count(*) from pg_tables where schemaname = 'public' and tableowner = 'app_user'")" = "0" ] || { echo "migrate: app_user must not own tables" >&2; exit 1; }
[ "$($PSQL -tA -c "select rolbypassrls from pg_roles where rolname = 'app_user'")" = "f" ] || { echo "migrate: app_user must not bypass RLS" >&2; exit 1; }
# api·embed ID 는 관리자 그룹(azure_pg_admin)·슈퍼유저·RLS 우회 구성원이 아니어야 한다
for ident in "$API_IDENTITY_NAME" "$EMBED_IDENTITY_NAME" "${EVAL_IDENTITY_NAME:-}"; do
  [ -n "$ident" ] || continue
  # psql -c 는 :'var' 보간을 하지 않으므로 표준 입력으로 보낸다
  bad="$(echo "select count(*) from pg_roles r where r.rolname = :'ident' and (r.rolsuper or r.rolbypassrls or pg_has_role(r.oid, 'azure_pg_admin', 'member'))" | $PSQL -tA -v ident="$ident")"
  [ "$bad" = "0" ] || { echo "migrate: $ident must not be admin/superuser/bypassrls" >&2; exit 1; }
done
echo "migrate: done"
