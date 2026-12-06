"""세 번째 리비전: RLS 정책의 빈 문자열 처리(G1 결정, roadmap R1의 "리비전 두 개"에서 하나 추가).

풀에서 재사용된 연결은 SET LOCAL 트랜잭션이 끝나면 app.current_org가 NULL이 아니라 빈 문자열이 되어
``''::uuid`` 오류가 난다. 정책 식을 ``nullif(current_setting('app.current_org', true), '')::uuid``로 바꿔
컨텍스트가 없으면 오류 없이 0건이 되게 한다. 정책 목록은 pg_policies에서 읽는다(하드코딩 없음).
정책 이름·명령·역할은 그대로, 회사 일치 조건 외의 의미는 바꾸지 않는다.
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# pg_policies가 보여 주는 식의 형태(pg_get_expr 출력)
_OLD = "(current_setting('app.current_org'::text, true))::uuid"
_NEW = "(NULLIF(current_setting('app.current_org'::text, true), ''::text))::uuid"

# 변환 뒤 남아서는 안 되는 정책의 조건(upgrade: nullif 없는 정책, downgrade: nullif 든 정책)
_NO_NULLIF = (
    r"((coalesce(qual, '') ~ 'app\.current_org' AND qual !~* 'nullif')"
    r" OR (coalesce(with_check, '') ~ 'app\.current_org' AND with_check !~* 'nullif'))"
)
_HAS_NULLIF = "(coalesce(qual, '') ~* 'nullif' OR coalesce(with_check, '') ~* 'nullif')"


def _rewrite_sql(src: str, dst: str, leftover: str) -> str:
    return rf"""
DO $do$
DECLARE
    r record;
    v_left text;
    v_using text;
    v_check text;
BEGIN
    FOR r IN
        SELECT schemaname, tablename, policyname, qual, with_check
          FROM pg_policies
         WHERE position($src${src}$src$ IN coalesce(qual, '')) > 0
            OR position($src${src}$src$ IN coalesce(with_check, '')) > 0
    LOOP
        v_using := replace(r.qual, $src${src}$src$, $dst${dst}$dst$);
        v_check := replace(r.with_check, $src${src}$src$, $dst${dst}$dst$);
        IF v_using IS NOT NULL AND v_check IS NOT NULL THEN
            EXECUTE format('ALTER POLICY %I ON %I.%I USING (%s) WITH CHECK (%s)',
                           r.policyname, r.schemaname, r.tablename, v_using, v_check);
        ELSIF v_using IS NOT NULL THEN
            EXECUTE format('ALTER POLICY %I ON %I.%I USING (%s)',
                           r.policyname, r.schemaname, r.tablename, v_using);
        ELSE
            EXECUTE format('ALTER POLICY %I ON %I.%I WITH CHECK (%s)',
                           r.policyname, r.schemaname, r.tablename, v_check);
        END IF;
        RAISE NOTICE 'policy rewritten: %.%', r.tablename, r.policyname;
    END LOOP;

    -- 일치하는 정책이 하나도 없었거나 형태가 달라 못 바꾼 정책이 남았다면 조용히 넘어가지 않는다
    SELECT string_agg(tablename || '.' || policyname, ', ') INTO v_left
      FROM pg_policies
     WHERE (coalesce(qual, '') ~ 'app\.current_org' OR coalesce(with_check, '') ~ 'app\.current_org')
       AND {leftover};
    IF v_left IS NOT NULL THEN
        RAISE EXCEPTION 'RLS policies not rewritten (unexpected expression form): %', v_left;
    END IF;
END
$do$;
"""  # noqa: S608 (인자는 모듈 상수)


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(_rewrite_sql(_OLD, _NEW, _NO_NULLIF))


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(_rewrite_sql(_NEW, _OLD, _HAS_NULLIF))
