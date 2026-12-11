#!/bin/sh
# 시드 로더. demo_seed.sql·pilot_seed.sql·example2_tuvsud_seed.sql은 \copy(클라이언트 측 상대 경로)를 쓰므로 psql로 그대로 실행한다.
# 사용: sh db/seed.sh [demo|pilot|example2|litellm|all]   (기본 all)
#   all = demo + (SEED_PILOT=true면 pilot) + (SEED_EXAMPLE2=true면 example2) + litellm DB
#   example2 = TÜV SÜD 자체 인증 경로 예시 회사(가상, ADR-017)
# 접속은 PGHOST·PGPORT·PGUSER·PGPASSWORD·PGDATABASE(마이그레이션 계정). 스키마는 `alembic upgrade head`가 먼저 만든다.
# 재실행 안전: 이미 적재됐으면 건너뛴다. 시드는 단일 트랜잭션이라 중간에 실패해도 일부만 남지 않는다.
set -eu
cd "$(dirname "$0")/.."

PSQL="psql -X -q -v ON_ERROR_STOP=1"
exists() { [ "$($PSQL -tA -c "$1")" = "1" ]; }

seed_demo() {
  if exists "select 1 from organization where id = '00000000-0000-0000-0000-00000000d001'"; then
    echo "seed: demo already loaded, skip"
  else
    $PSQL --single-transaction -f db/demo_seed.sql
    echo "seed: demo loaded"
  fi
}

seed_pilot() {
  if exists "select 1 from organization where id = '00000000-0000-0000-0000-00000000f001'"; then
    echo "seed: pilot already loaded, skip"
  else
    $PSQL --single-transaction -f db/pilot_seed.sql
    echo "seed: pilot loaded"
  fi
}

seed_example2() {
  if exists "select 1 from organization where id = '00000000-0000-0000-0000-000000007001'"; then
    echo "seed: example2 already loaded, skip"
  else
    $PSQL --single-transaction -f db/example2_tuvsud_seed.sql
    echo "seed: example2 loaded"
  fi
}

create_litellm() {
  if exists "select 1 from pg_database where datname = 'litellm'"; then
    echo "seed: litellm database exists, skip"
  else
    $PSQL -c 'create database litellm'
    echo "seed: litellm database created"
  fi
}

case "${1:-all}" in
  demo) seed_demo ;;
  pilot) seed_demo; seed_pilot ;;
  example2) seed_demo; seed_example2 ;;
  litellm) create_litellm ;;
  all)
    seed_demo
    if [ "${SEED_PILOT:-false}" = "true" ]; then seed_pilot; fi
    if [ "${SEED_EXAMPLE2:-false}" = "true" ]; then seed_example2; fi
    create_litellm
    ;;
  *) echo "usage: $0 [demo|pilot|example2|litellm|all]" >&2; exit 2 ;;
esac
