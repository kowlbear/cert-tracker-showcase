#!/bin/sh
# 데모 프로필 마이그레이션 Job 본문 (compose 의 migrate 서비스에 해당). 재실행 안전.
# 환경: PGHOST PGUSER(migrator) PGPASSWORD APP_USER_PASSWORD DB_SQL_DIR SEED_PILOT. 비밀은 출력하지 않는다.
# 로컬은 migrator 가 슈퍼유저지만 관리형 PostgreSQL 은 아니다. 그래서 DB 를 migrator 소유로 직접 만들고,
# app_user 는 슈퍼유저·소유자가 아닌 일반 로그인 역할로 먼저 만든다(RLS 동작 조건, CLAUDE.md 절대 규칙 2).
set -eu
PSQL="psql -X -q -v ON_ERROR_STOP=1"

export PGDATABASE=postgres
if [ "$($PSQL -tA -c "select 1 from pg_database where datname = 'tracker'")" != "1" ]; then
  $PSQL -c 'create database tracker'
  echo "migrate: tracker database created"
fi

export PGDATABASE=tracker
# schema.sql 은 app_user 가 없을 때만 로컬 개발 비밀번호로 만든다. 먼저 실제 비밀번호로 만들어 그 분기를 건너뛰게 한다.
$PSQL -v pw="$APP_USER_PASSWORD" <<'SQL'
select format('create role app_user login password %L', :'pw')
 where not exists (select 1 from pg_roles where rolname = 'app_user') \gexec
select format('alter role app_user password %L', :'pw') \gexec
SQL
echo "migrate: app_user ready"

alembic upgrade head
sh /kit/db/seed.sh all

# 권한 구조 점검: app_user 는 슈퍼유저가 아니고 테이블 소유자도 아니어야 한다
$PSQL -tA -c "select 'app_user superuser=' || rolsuper from pg_roles where rolname = 'app_user'"
$PSQL -tA -c "select 'tables owned by app_user=' || count(*) from pg_tables where schemaname = 'public' and tableowner = 'app_user'"
# 어긋나면 Job 을 실패시킨다(RLS 가 동작하지 않는 구성으로 앱을 띄우지 않는다)
[ "$($PSQL -tA -c "select rolsuper from pg_roles where rolname = 'app_user'")" = "f" ] || { echo "migrate: app_user must not be superuser" >&2; exit 1; }
[ "$($PSQL -tA -c "select count(*) from pg_tables where schemaname = 'public' and tableowner = 'app_user'")" = "0" ] || { echo "migrate: app_user must not own tables" >&2; exit 1; }
echo "migrate: done"
