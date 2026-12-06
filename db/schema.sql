-- =====================================================================
-- 인증 트래커 Phase 1 스키마 (IEC 62443 모듈 + 인증 코파일럿 + 연동 기반 훅)
-- PostgreSQL 16 / 로컬 docker와 Azure PostgreSQL Flexible Server 공통
-- 실제 개발에서는 마이그레이션 도구(Alembic) 첫 리비전으로 옮긴다.
-- =====================================================================

-- ---------- 계정·권한 ----------
CREATE TABLE organization (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name                text NOT NULL,
    country             text NOT NULL DEFAULT 'KR',
    role_profiles       text[] NOT NULL DEFAULT ARRAY['packaging_process'],
    baseline_date       date NOT NULL DEFAULT DATE '2026-06-01',
    allow_self_approval boolean NOT NULL DEFAULT false,
    created_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE member (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id   uuid NOT NULL REFERENCES organization(id),
    email             text NOT NULL,
    display_name      text NOT NULL,
    org_role          text NOT NULL CHECK (org_role IN ('admin','editor','viewer')),
    baseline_override date,
    identity_provider text NOT NULL DEFAULT 'email_invite',
    invited_at        timestamptz NOT NULL DEFAULT now(),
    joined_at         timestamptz,
    UNIQUE (organization_id, email)
);

CREATE TABLE platform_role (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email       text NOT NULL,
    role        text NOT NULL CHECK (role IN ('developer','operator')),
    granted_by  text NOT NULL,
    granted_at  timestamptz NOT NULL DEFAULT now(),
    revoked_at  timestamptz
);

-- ---------- ① 통제 카탈로그 (회사 공통, RLS 없음) ----------
CREATE TABLE control_catalog (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source        text NOT NULL,          -- IEC62443-4-1, IEC62443-4-2, (Phase 2) CRA, PPWR ...
    version       text NOT NULL,
    published_at  date,
    supersedes_id uuid REFERENCES control_catalog(id),
    UNIQUE (source, version)
);

CREATE TABLE control (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    catalog_id        uuid NOT NULL REFERENCES control_catalog(id),
    code              text NOT NULL,       -- SM-1, CR 1.7, CR 1.7 RE(1) ...
    parent_code       text,                -- RE의 상위 CR
    group_code        text NOT NULL,       -- SM, SR ... / FR1 ... FR7
    group_name_ko     text NOT NULL,
    title_en          text NOT NULL,       -- 표준의 짧은 제목 (본문 아님)
    title_ko          text NOT NULL,
    summary_ko        text,                -- 자체 작성 요약 (표준 본문 재현 금지)
    evidence_guide_ko text,                -- 자체 작성 증적 예시
    level_type        text NOT NULL CHECK (level_type IN ('SL','ML','none')),
    component_scope   text NOT NULL DEFAULT 'all' CHECK (component_scope IN ('all','SAR','EDR','HDR','NDR')),
    sort_order        integer NOT NULL DEFAULT 0,
    verified          boolean NOT NULL DEFAULT false,   -- 라이선스 원문 대조 완료 여부
    UNIQUE (catalog_id, code)
);

CREATE TABLE control_mapping (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    from_control_id uuid NOT NULL REFERENCES control(id),
    to_control_id   uuid NOT NULL REFERENCES control(id),
    relation        text NOT NULL CHECK (relation IN ('equivalent','partial','supports')),
    source_ref      text,
    status          text NOT NULL DEFAULT 'approved' CHECK (status IN ('proposed','approved','rejected')),
    proposed_by     text NOT NULL DEFAULT 'human' CHECK (proposed_by IN ('human','agent')),
    UNIQUE (from_control_id, to_control_id)
);

CREATE TABLE profile (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name         text NOT NULL,
    kind         text NOT NULL CHECK (kind IN ('role_template','cert_baseline')),
    standard     text NOT NULL,            -- IEC62443-4-1 | IEC62443-4-2
    target_level smallint,                 -- 4-1: ML, 4-2: SL
    version      text NOT NULL,
    published_at date,
    UNIQUE (name, version)
);

CREATE TABLE profile_control (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    profile_id           uuid NOT NULL REFERENCES profile(id),
    control_id           uuid NOT NULL REFERENCES control(id),
    locked               boolean NOT NULL DEFAULT true,
    default_target_level smallint,
    UNIQUE (profile_id, control_id)
);

-- ---------- ② 실행 ----------
CREATE TABLE product (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    code            text NOT NULL,
    name            text NOT NULL,
    type            text NOT NULL CHECK (type IN ('digital_product','packaging','process')),
    component_type  text CHECK (component_type IN ('SAR','EDR','HDR','NDR')),
    cra_class       text,
    notes           text,
    UNIQUE (organization_id, code)
);

CREATE TABLE certification_target (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    code            text NOT NULL,
    name            text NOT NULL,
    product_id      uuid REFERENCES product(id),
    profile_id      uuid NOT NULL REFERENCES profile(id),
    standard        text NOT NULL,
    scheme          text NOT NULL CHECK (scheme IN ('ISASecure_SDLA','ISASecure_CSA','ISASecure_SSA','IECEE_CB','TUV_mark','self_assessment')),
    target_level    smallint NOT NULL,
    status          text NOT NULL DEFAULT 'preparing' CHECK (status IN ('preparing','in_audit','certified','expired')),
    cert_body       text,
    cert_no         text,
    valid_until     date,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (organization_id, code)
);

CREATE TABLE target_control (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id        uuid NOT NULL REFERENCES organization(id),
    target_id              uuid NOT NULL REFERENCES certification_target(id),
    control_id             uuid NOT NULL REFERENCES control(id),
    applicable             boolean NOT NULL DEFAULT true,
    exclusion_reason       text,
    exclusion_requested_by uuid REFERENCES member(id),
    exclusion_approved_by  uuid REFERENCES member(id),
    level_target           smallint,
    level_achieved         smallint,
    status                 text NOT NULL DEFAULT 'not_started' CHECK (status IN ('not_started','in_progress','done','excluded')),
    owner_member_id        uuid REFERENCES member(id),
    due_date               date,
    updated_at             timestamptz NOT NULL DEFAULT now(),
    UNIQUE (target_id, control_id),
    CHECK (status <> 'excluded' OR (applicable = false AND exclusion_reason IS NOT NULL AND exclusion_approved_by IS NOT NULL))
);

CREATE TABLE task (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id    uuid NOT NULL REFERENCES organization(id),
    target_id          uuid NOT NULL REFERENCES certification_target(id),
    target_control_id  uuid REFERENCES target_control(id),
    title              text NOT NULL,
    assignee_member_id uuid REFERENCES member(id),
    start_date         date,
    due_date           date,
    depends_on         uuid[] NOT NULL DEFAULT '{}',   -- Phase 4 선후행에 사용
    milestone          boolean NOT NULL DEFAULT false,
    done_at            timestamptz,
    created_by         uuid REFERENCES member(id),
    source             text NOT NULL DEFAULT 'user' CHECK (source IN ('user','copilot_proposal'))
);

-- ---------- ③ 증적·승인 ----------
CREATE TABLE evidence (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    code            text NOT NULL,                 -- EV-0001
    title           text NOT NULL,
    type            text NOT NULL,                 -- procedure, design, test_report, record ...
    description     text,
    current_version integer NOT NULL DEFAULT 1,
    expiry_date     date,
    created_by      uuid REFERENCES member(id),
    UNIQUE (organization_id, code)
);

CREATE TABLE evidence_version (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    evidence_id     uuid NOT NULL REFERENCES evidence(id),
    version         integer NOT NULL,
    blob_path       text NOT NULL,
    sha256          char(64) NOT NULL,
    uploaded_by     uuid NOT NULL REFERENCES member(id),
    uploaded_at     timestamptz NOT NULL DEFAULT now(),
    approval_status text NOT NULL DEFAULT 'draft' CHECK (approval_status IN ('draft','pending','approved','rejected')),
    UNIQUE (evidence_id, version)
);

CREATE TABLE evidence_link (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id   uuid NOT NULL REFERENCES organization(id),
    evidence_id       uuid NOT NULL REFERENCES evidence(id),
    target_control_id uuid NOT NULL REFERENCES target_control(id),
    linked_by         uuid REFERENCES member(id),
    linked_at         timestamptz NOT NULL DEFAULT now(),
    source            text NOT NULL DEFAULT 'user' CHECK (source IN ('user','copilot_proposal')),
    UNIQUE (evidence_id, target_control_id)
);

CREATE TABLE review_step (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id     uuid NOT NULL REFERENCES organization(id),
    evidence_version_id uuid NOT NULL REFERENCES evidence_version(id),
    stage               text NOT NULL CHECK (stage IN ('submit','review','approve')),
    actor_member_id     uuid NOT NULL REFERENCES member(id),
    decision            text NOT NULL CHECK (decision IN ('submitted','approved','rejected')),
    comment             text,
    at                  timestamptz NOT NULL DEFAULT now()
);

-- 자기 승인 방지: 승인 단계의 행위자는 업로더와 달라야 한다 (회사 설정으로 완화 가능)
CREATE FUNCTION enforce_no_self_approval() RETURNS trigger AS $$
DECLARE
    v_uploader uuid;
    v_allow    boolean;
BEGIN
    IF NEW.stage = 'approve' THEN
        SELECT ev.uploaded_by, o.allow_self_approval
          INTO v_uploader, v_allow
          FROM evidence_version ev JOIN organization o ON o.id = ev.organization_id
         WHERE ev.id = NEW.evidence_version_id;
        IF v_uploader = NEW.actor_member_id AND NOT v_allow THEN
            RAISE EXCEPTION 'self approval is not allowed (evidence_version %)', NEW.evidence_version_id
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_no_self_approval BEFORE INSERT ON review_step
    FOR EACH ROW EXECUTE FUNCTION enforce_no_self_approval();

-- ---------- 감사 로그 (추가 전용 + 해시 체인) ----------
CREATE TABLE audit_event (
    id              bigserial PRIMARY KEY,
    organization_id uuid NOT NULL REFERENCES organization(id),
    actor_kind      text NOT NULL CHECK (actor_kind IN ('member','copilot','system')),
    actor_member_id uuid REFERENCES member(id),
    action          text NOT NULL,
    object_type     text NOT NULL,
    object_id       uuid,
    object_version  integer,
    payload         jsonb NOT NULL DEFAULT '{}',
    at              timestamptz NOT NULL DEFAULT now(),
    hash_prev       char(64),
    hash            char(64) NOT NULL
);

CREATE FUNCTION audit_event_chain() RETURNS trigger AS $$
DECLARE
    v_prev char(64);
BEGIN
    -- 같은 회사의 이벤트를 직렬화해 체인이 갈라지지 않게 한다
    PERFORM pg_advisory_xact_lock(hashtext(NEW.organization_id::text));
    SELECT hash INTO v_prev FROM audit_event
     WHERE organization_id = NEW.organization_id
     ORDER BY id DESC LIMIT 1;
    NEW.hash_prev := v_prev;
    NEW.hash := encode(sha256(convert_to(
        coalesce(v_prev,'') || '|' || NEW.organization_id::text || '|' || NEW.actor_kind || '|' ||
        coalesce(NEW.actor_member_id::text,'') || '|' || NEW.action || '|' || NEW.object_type || '|' ||
        coalesce(NEW.object_id::text,'') || '|' || coalesce(NEW.object_version::text,'') || '|' ||
        NEW.payload::text || '|' || NEW.at::text, 'UTF8')), 'hex');
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_audit_chain BEFORE INSERT ON audit_event
    FOR EACH ROW EXECUTE FUNCTION audit_event_chain();

CREATE FUNCTION audit_event_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_event is append-only';
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_audit_no_update BEFORE UPDATE OR DELETE ON audit_event
    FOR EACH ROW EXECUTE FUNCTION audit_event_immutable();

-- ---------- 인증 코파일럿 ----------
CREATE TABLE copilot_session (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    member_id       uuid NOT NULL REFERENCES member(id),
    view_context    jsonb NOT NULL DEFAULT '{}',
    started_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE copilot_message (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    session_id      uuid NOT NULL REFERENCES copilot_session(id),
    role            text NOT NULL CHECK (role IN ('user','assistant','tool')),
    content         text NOT NULL,
    tool_name       text,
    tool_args       jsonb,
    model           text,
    tokens_in       integer,
    tokens_out      integer,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE copilot_proposal (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    session_id      uuid NOT NULL REFERENCES copilot_session(id),
    kind            text NOT NULL CHECK (kind IN ('task','evidence_link')),
    payload         jsonb NOT NULL,
    reason          text NOT NULL,
    status          text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','accepted','rejected','expired')),
    decided_by      uuid REFERENCES member(id),
    decided_at      timestamptz,
    result_id       uuid
);

CREATE TABLE copilot_feedback (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    message_id      uuid NOT NULL REFERENCES copilot_message(id),
    member_id       uuid NOT NULL REFERENCES member(id),
    rating          smallint NOT NULL CHECK (rating IN (-1, 1)),
    reason          text,
    created_at      timestamptz NOT NULL DEFAULT now()
);

-- ---------- 연동 기반 훅 (Phase 1은 스키마와 제품 CSV만) ----------
CREATE TABLE supplier (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    name            text NOT NULL,
    country         text,
    contact_email   text
);

CREATE TABLE external_ref (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    entity_type     text NOT NULL,
    entity_id       uuid NOT NULL,
    system          text NOT NULL CHECK (system IN ('erp','groupware','plm','other')),
    system_name     text NOT NULL,
    external_id     text NOT NULL,
    synced_at       timestamptz,
    UNIQUE (organization_id, system_name, entity_type, external_id)
);

CREATE TABLE import_batch (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    entity_type     text NOT NULL,
    source          text NOT NULL CHECK (source IN ('csv','api')),
    idempotency_key text NOT NULL,
    status          text NOT NULL DEFAULT 'staged' CHECK (status IN ('staged','validated','applied','failed')),
    total           integer NOT NULL DEFAULT 0,
    failed          integer NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (organization_id, idempotency_key)
);

CREATE TABLE import_row (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    batch_id        uuid NOT NULL REFERENCES import_batch(id),
    row_no          integer NOT NULL,
    payload         jsonb NOT NULL,
    status          text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','ok','error')),
    error           text
);

CREATE TABLE outbox_event (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organization(id),
    type            text NOT NULL,
    schema_version  text NOT NULL DEFAULT 'v1',
    payload         jsonb NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    published_at    timestamptz            -- Phase 2부터 Service Bus 발행 시 기록
);

-- ---------- 조회용 뷰 (대시보드와 코파일럿 도구가 같은 숫자를 쓰게) ----------
CREATE VIEW v_target_group_progress WITH (security_invoker = true) AS
SELECT tc.organization_id,
       tc.target_id,
       c.group_code,
       min(c.group_name_ko)                                        AS group_name_ko,
       count(*) FILTER (WHERE tc.applicable)                        AS total,
       count(*) FILTER (WHERE tc.applicable AND tc.status = 'done') AS done,
       count(*) FILTER (WHERE NOT tc.applicable)                    AS excluded,
       round(100.0 * count(*) FILTER (WHERE tc.applicable AND tc.status = 'done')
             / nullif(count(*) FILTER (WHERE tc.applicable), 0), 1) AS progress_pct,
       min(tc.level_target)   FILTER (WHERE tc.applicable)          AS level_target,
       min(tc.level_achieved) FILTER (WHERE tc.applicable)          AS level_achieved
  FROM target_control tc
  JOIN control c ON c.id = tc.control_id
 GROUP BY tc.organization_id, tc.target_id, c.group_code;

CREATE VIEW v_target_progress WITH (security_invoker = true) AS
SELECT t.organization_id,
       t.id   AS target_id,
       t.code AS target_code,
       t.name,
       count(tc.*) FILTER (WHERE tc.applicable)                                          AS total,
       count(tc.*) FILTER (WHERE tc.applicable AND tc.status = 'done')                   AS done,
       round(100.0 * count(tc.*) FILTER (WHERE tc.applicable AND tc.status = 'done')
             / nullif(count(tc.*) FILTER (WHERE tc.applicable), 0), 1)                   AS progress_pct,
       count(tc.*) FILTER (WHERE tc.applicable AND (tc.status <> 'done'
             OR coalesce(tc.level_achieved, 0) < coalesce(tc.level_target, 0)))          AS gap_count
  FROM certification_target t
  LEFT JOIN target_control tc ON tc.target_id = t.id
 GROUP BY t.organization_id, t.id, t.code, t.name;

-- ---------- 행 수준 보안 (회사 격리) ----------
-- 앱은 요청마다 SET LOCAL app.current_org = '<uuid>' 후 쿼리한다. 앱 DB 계정은 테이블 소유자가 아니어야 한다.
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'member','product','certification_target','target_control','task',
        'evidence','evidence_version','evidence_link','review_step','audit_event',
        'copilot_session','copilot_message','copilot_proposal','copilot_feedback',
        'supplier','external_ref','import_batch','import_row','outbox_event']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY org_isolation ON %I USING (organization_id = current_setting(''app.current_org'', true)::uuid) '
            'WITH CHECK (organization_id = current_setting(''app.current_org'', true)::uuid)', t);
    END LOOP;
END $$;

ALTER TABLE organization ENABLE ROW LEVEL SECURITY;
CREATE POLICY org_self ON organization USING (id = current_setting('app.current_org', true)::uuid);

-- 앱 실행 계정 (마이그레이션 계정과 분리)
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user') THEN
        CREATE ROLE app_user LOGIN PASSWORD 'change-me-local-only';
    END IF;
END $$;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user;
REVOKE UPDATE, DELETE ON audit_event FROM app_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user;
