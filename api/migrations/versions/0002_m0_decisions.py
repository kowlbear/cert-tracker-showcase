"""두 번째 리비전: M0 결정 보완(roadmap R1, m0_orientation 3.3·3.4절).

C1 copilot_message 컬럼, C2 copilot_proposal 컬럼, C3 승인된 증적 버전 변경 차단,
C4·C5 감사 해시의 시간대 독립(함수 단위 UTC 고정), D1 resolve_membership, D2 platform_audit_event,
DB 롤 시간대 UTC 고정.

기존 트리거(enforce_no_self_approval, audit_event_chain, audit_event_immutable)는 끄거나 바꾸지 않는다.
audit_event_chain에는 함수 속성 timezone=UTC만 덧붙인다(해시 알고리즘은 그대로).
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UPGRADE_SQL = r"""
-- C1: 코파일럿 메시지 관측 컬럼
ALTER TABLE copilot_message
    ADD COLUMN request_id      text,
    ADD COLUMN scenario        text,
    ADD COLUMN first_token_ms  integer,
    ADD COLUMN citation_count  integer NOT NULL DEFAULT 0,
    ADD COLUMN revisions       integer NOT NULL DEFAULT 0;

-- C2: 제안 생성·만료 시각, 근거 메시지
ALTER TABLE copilot_proposal
    ADD COLUMN created_at timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN expires_at timestamptz NOT NULL DEFAULT (now() + interval '24 hours'),
    ADD COLUMN message_id uuid REFERENCES copilot_message(id);

-- C3: 승인된 증적 버전의 파일 경로·해시 변경 차단 (승인된 증적은 새 버전으로만 바뀐다)
CREATE FUNCTION evidence_version_approved_immutable() RETURNS trigger AS $$
BEGIN
    IF OLD.approval_status = 'approved'
       AND (NEW.blob_path IS DISTINCT FROM OLD.blob_path OR NEW.sha256 IS DISTINCT FROM OLD.sha256) THEN
        RAISE EXCEPTION 'approved evidence_version is immutable (blob_path, sha256); create a new version'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_evidence_version_approved_immutable BEFORE UPDATE ON evidence_version
    FOR EACH ROW EXECUTE FUNCTION evidence_version_approved_immutable();

-- C4: 감사 해시가 at::text(세션 시간대 의존)를 쓰므로 함수 실행 중 시간대를 UTC로 고정한다.
ALTER FUNCTION audit_event_chain() SET timezone = 'UTC';
ALTER ROLE app_user SET timezone = 'UTC';
ALTER ROLE migrator SET timezone = 'UTC';

-- D2: 플랫폼 감사 (회사 없음, 추가 전용, 자체 해시 체인)
CREATE TABLE platform_audit_event (
    id          bigserial PRIMARY KEY,
    actor_email text NOT NULL,
    actor_role  text NOT NULL CHECK (actor_role IN ('developer','operator')),
    action      text NOT NULL,
    object_type text NOT NULL,
    object_id   text,
    payload     jsonb NOT NULL DEFAULT '{}',
    at          timestamptz NOT NULL DEFAULT now(),
    hash_prev   char(64),
    hash        char(64) NOT NULL
);

CREATE FUNCTION platform_audit_event_chain() RETURNS trigger AS $$
DECLARE
    v_prev char(64);
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('platform_audit_event'));
    SELECT hash INTO v_prev FROM platform_audit_event ORDER BY id DESC LIMIT 1;
    NEW.hash_prev := v_prev;
    NEW.hash := encode(sha256(convert_to(
        coalesce(v_prev,'') || '|' || NEW.actor_email || '|' || NEW.actor_role || '|' ||
        NEW.action || '|' || NEW.object_type || '|' || coalesce(NEW.object_id,'') || '|' ||
        NEW.payload::text || '|' || NEW.at::text, 'UTF8')), 'hex');
    RETURN NEW;
END $$ LANGUAGE plpgsql SET timezone = 'UTC';

CREATE TRIGGER trg_platform_audit_chain BEFORE INSERT ON platform_audit_event
    FOR EACH ROW EXECUTE FUNCTION platform_audit_event_chain();

CREATE FUNCTION platform_audit_event_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'platform_audit_event is append-only';
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_platform_audit_no_update BEFORE UPDATE OR DELETE ON platform_audit_event
    FOR EACH ROW EXECUTE FUNCTION platform_audit_event_immutable();

GRANT SELECT, INSERT ON platform_audit_event TO app_user;
GRANT USAGE, SELECT ON SEQUENCE platform_audit_event_id_seq TO app_user;

-- D1: 로그인·초대 수락 시 회사를 정하는 유일한 RLS 예외. 회사·역할만 반환한다.
-- 소유자(migrator)는 RLS 대상이 아니므로 member 전체를 볼 수 있다.
CREATE FUNCTION resolve_membership(p_email text, p_include_pending boolean DEFAULT false)
RETURNS TABLE (organization_id uuid, org_role text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    SELECT m.organization_id, m.org_role
      FROM public.member m
     WHERE lower(m.email) = lower(p_email)
       AND (p_include_pending OR m.joined_at IS NOT NULL);
$$;
REVOKE ALL ON FUNCTION resolve_membership(text, boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION resolve_membership(text, boolean) TO app_user;
"""

DOWNGRADE_SQL = r"""
DROP FUNCTION resolve_membership(text, boolean);
DROP TABLE platform_audit_event;
DROP FUNCTION platform_audit_event_chain();
DROP FUNCTION platform_audit_event_immutable();
ALTER ROLE migrator RESET timezone;
ALTER ROLE app_user RESET timezone;
ALTER FUNCTION audit_event_chain() RESET timezone;
DROP TRIGGER trg_evidence_version_approved_immutable ON evidence_version;
DROP FUNCTION evidence_version_approved_immutable();
ALTER TABLE copilot_proposal DROP COLUMN message_id, DROP COLUMN expires_at, DROP COLUMN created_at;
ALTER TABLE copilot_message DROP COLUMN revisions, DROP COLUMN citation_count,
    DROP COLUMN first_token_ms, DROP COLUMN scenario, DROP COLUMN request_id;
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE_SQL)
