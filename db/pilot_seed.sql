-- =====================================================================
-- 파일럿 시드 (Phase 1b Azure 파일럿용 목업 데이터)
-- 실행 순서: schema.sql → demo_seed.sql(카탈로그·기준선 포함) → schema_search.sql → pilot_seed.sql
--   psql -v ON_ERROR_STOP=1 -f db/pilot_seed.sql   (작업 디렉터리 = phase0-kit, 마이그레이션 계정)
-- 파일럿 대상: 산업용 L2 네트워크 스위치(목업) (2026-11-28 결정)
--
-- ⚠ 목업 데이터 주의
--   - 제품의 기능 범주만 시판 산업용 이더넷 L2 스위치의 일반 사양을 참고했다.
--   - 진척·담당·증적·승인·제외 기록은 모두 가상이며 실제 제품·제조사의 IEC 62443 인증 상태·문서와 무관하다.
--   - 외부 발표·공유 화면에는 이 데이터를 실제 인증 현황처럼 보여주지 않는다 (외부용은 가상 제품 IS-2000 데모 시드 사용).
--   - 구성원은 자리표시자다. 파일럿 시작 시 회사 관리자가 실제 사용자를 이메일로 초대하고 담당을 다시 배정한다.
-- 데모 시드(평가 세트 기준 데이터)와 회사가 다르므로 평가 수치(20.8%, 38.3% 등)는 바뀌지 않는다.
-- =====================================================================

-- ---------- 회사·구성원 ----------
INSERT INTO organization (id, name, role_profiles) VALUES
  ('00000000-0000-0000-0000-00000000f001', '파일럿 회사 (목업)', ARRAY['manufacturer_ot']);

INSERT INTO member (id, organization_id, email, display_name, org_role, joined_at) VALUES
  ('00000000-0000-0000-0000-0000000c0001','00000000-0000-0000-0000-00000000f001','pilot-admin@pilot.example', '파일럿 관리자','admin',  now()),
  ('00000000-0000-0000-0000-0000000c0002','00000000-0000-0000-0000-00000000f001','pilot-fw@pilot.example',    '펌웨어 담당',  'editor', now()),
  ('00000000-0000-0000-0000-0000000c0003','00000000-0000-0000-0000-00000000f001','pilot-qa@pilot.example',    '검증 담당',    'editor', now()),
  ('00000000-0000-0000-0000-0000000c0004','00000000-0000-0000-0000-00000000f001','pilot-pm@pilot.example',    '인증 PM',      'editor', now()),
  ('00000000-0000-0000-0000-0000000c0005','00000000-0000-0000-0000-00000000f001','pilot-viewer@pilot.example','경영 열람',    'viewer', now());

-- ---------- 제품·인증 목표 ----------
INSERT INTO product (organization_id, code, name, type, component_type, notes) VALUES
  ('00000000-0000-0000-0000-00000000f001', 'SWITCH-IE-L2', '산업용 L2 네트워크 스위치 (목업)', 'digital_product', 'NDR',
   '[목업] 기능 범주만 일반 사양 참고: DIN 레일형 L2 관리형 산업용 이더넷 스위치, VLAN, 링 이중화, IGMP 스누핑, 웹·SSH·SNMPv3 관리, 무선 없음. '
   || '진척·증적·승인 기록은 가상이며 실제 제품·제조사의 인증 상태와 무관');

INSERT INTO certification_target (organization_id, code, name, product_id, profile_id, standard, scheme, target_level, cert_body)
VALUES
  ('00000000-0000-0000-0000-00000000f001', 'P-SDLA', '파일럿 보안 개발 수명주기 (4-1 ML-2, 목업)', NULL,
   (SELECT id FROM profile WHERE standard = 'IEC62443-4-1'), 'IEC62443-4-1', 'IECEE_CB', 2, '미정'),
  ('00000000-0000-0000-0000-00000000f001', 'P-SWITCH-SL2', '산업용 L2 스위치 구성요소 인증 (4-2 SL-2, 목업)',
   (SELECT id FROM product WHERE code = 'SWITCH-IE-L2' AND organization_id = '00000000-0000-0000-0000-00000000f001'),
   (SELECT id FROM profile WHERE standard = 'IEC62443-4-2'), 'IEC62443-4-2', 'IECEE_CB', 2, '미정');

-- 4-2 제품 목표의 선행 4-1 개발 프로세스 목표 (ADR-016 C10)
UPDATE certification_target
   SET prerequisite_target_id = (SELECT id FROM certification_target WHERE code = 'P-SDLA')
 WHERE code = 'P-SWITCH-SL2';

INSERT INTO target_control (organization_id, target_id, control_id, level_target, level_achieved)
SELECT t.organization_id, t.id, pc.control_id, t.target_level, 1
  FROM certification_target t JOIN profile_control pc ON pc.profile_id = t.profile_id
 WHERE t.organization_id = '00000000-0000-0000-0000-00000000f001';

-- ---------- 요구사항 상태 (파일럿 시작 시점 가정: 2027-01 중순) ----------
CREATE TEMP TABLE pilot_status (target_code text, control_code text, status text, due date, owner uuid);
INSERT INTO pilot_status VALUES
  -- P-SDLA 완료 12건
  ('P-SDLA','SM-1','done',NULL,'00000000-0000-0000-0000-0000000c0004'),('P-SDLA','SM-2','done',NULL,'00000000-0000-0000-0000-0000000c0004'),
  ('P-SDLA','SM-3','done',NULL,'00000000-0000-0000-0000-0000000c0004'),('P-SDLA','SM-4','done',NULL,'00000000-0000-0000-0000-0000000c0004'),
  ('P-SDLA','SR-1','done',NULL,'00000000-0000-0000-0000-0000000c0002'),('P-SDLA','SR-2','done',NULL,'00000000-0000-0000-0000-0000000c0002'),
  ('P-SDLA','SD-1','done',NULL,'00000000-0000-0000-0000-0000000c0002'),('P-SDLA','SD-2','done',NULL,'00000000-0000-0000-0000-0000000c0002'),
  ('P-SDLA','SI-2','done',NULL,'00000000-0000-0000-0000-0000000c0002'),('P-SDLA','DM-1','done',NULL,'00000000-0000-0000-0000-0000000c0001'),
  ('P-SDLA','DM-2','done',NULL,'00000000-0000-0000-0000-0000000c0001'),('P-SDLA','DM-3','done',NULL,'00000000-0000-0000-0000-0000000c0001'),
  -- P-SDLA 진행 중·예정 8건
  ('P-SDLA','SM-6', 'in_progress',DATE '2027-01-29','00000000-0000-0000-0000-0000000c0002'),
  ('P-SDLA','SM-7', 'in_progress',DATE '2027-02-05','00000000-0000-0000-0000-0000000c0004'),
  ('P-SDLA','SR-3', 'in_progress',DATE '2027-01-22','00000000-0000-0000-0000-0000000c0002'),
  ('P-SDLA','SD-3', 'in_progress',DATE '2027-01-26','00000000-0000-0000-0000-0000000c0002'),
  ('P-SDLA','SVV-1','in_progress',DATE '2027-02-12','00000000-0000-0000-0000-0000000c0003'),
  ('P-SDLA','SVV-3','in_progress',DATE '2027-01-28','00000000-0000-0000-0000-0000000c0003'),
  ('P-SDLA','DM-4', 'not_started',DATE '2027-02-19','00000000-0000-0000-0000-0000000c0001'),
  ('P-SDLA','SUM-4','not_started',DATE '2027-02-26','00000000-0000-0000-0000-0000000c0002'),
  -- P-SWITCH-SL2 완료 9건
  ('P-SWITCH-SL2','CR 1.1','done',NULL,'00000000-0000-0000-0000-0000000c0002'),('P-SWITCH-SL2','CR 1.2','done',NULL,'00000000-0000-0000-0000-0000000c0002'),
  ('P-SWITCH-SL2','CR 1.3','done',NULL,'00000000-0000-0000-0000-0000000c0002'),('P-SWITCH-SL2','CR 1.5','done',NULL,'00000000-0000-0000-0000-0000000c0002'),
  ('P-SWITCH-SL2','CR 1.7','done',NULL,'00000000-0000-0000-0000-0000000c0002'),('P-SWITCH-SL2','CR 2.1','done',NULL,'00000000-0000-0000-0000-0000000c0002'),
  ('P-SWITCH-SL2','CR 3.1','done',NULL,'00000000-0000-0000-0000-0000000c0002'),('P-SWITCH-SL2','CR 4.1','done',NULL,'00000000-0000-0000-0000-0000000c0002'),
  ('P-SWITCH-SL2','CR 7.1','done',NULL,'00000000-0000-0000-0000-0000000c0003'),
  -- P-SWITCH-SL2 진행 중·예정 7건
  ('P-SWITCH-SL2','CR 1.8',  'in_progress',DATE '2027-01-27','00000000-0000-0000-0000-0000000c0002'),
  ('P-SWITCH-SL2','CR 2.8',  'in_progress',DATE '2027-01-25','00000000-0000-0000-0000-0000000c0002'),
  ('P-SWITCH-SL2','CR 3.4',  'in_progress',DATE '2027-02-03','00000000-0000-0000-0000-0000000c0002'),
  ('P-SWITCH-SL2','CR 3.5',  'in_progress',DATE '2027-01-30','00000000-0000-0000-0000-0000000c0003'),
  ('P-SWITCH-SL2','NDR 1.13','in_progress',DATE '2027-02-10','00000000-0000-0000-0000-0000000c0002'),
  ('P-SWITCH-SL2','NDR 3.10','not_started',DATE '2027-02-24','00000000-0000-0000-0000-0000000c0002'),
  ('P-SWITCH-SL2','CR 7.6',  'not_started',DATE '2027-02-17','00000000-0000-0000-0000-0000000c0003');

UPDATE target_control tc
   SET status = s.status, due_date = s.due, owner_member_id = s.owner,
       level_achieved = CASE WHEN s.status = 'done' THEN tc.level_target ELSE 1 END
  FROM pilot_status s, certification_target t, control c
 WHERE t.id = tc.target_id AND c.id = tc.control_id AND t.code = s.target_code AND c.code = s.control_code
   AND t.organization_id = '00000000-0000-0000-0000-00000000f001';

-- 제외 1건: 유선 스위치라 무선 기능 없음
UPDATE target_control tc
   SET applicable = false, status = 'excluded',
       exclusion_reason = '[목업] 유선 L2 스위치로 무선 인터페이스 없음 (목업 하드웨어 사양서 PILOT-HW-SPEC v1)',
       exclusion_requested_by = '00000000-0000-0000-0000-0000000c0002',
       exclusion_approved_by  = '00000000-0000-0000-0000-0000000c0001'
  FROM certification_target t, control c
 WHERE t.id = tc.target_id AND c.id = tc.control_id AND t.code = 'P-SWITCH-SL2' AND c.code = 'CR 2.2'
   AND t.organization_id = '00000000-0000-0000-0000-00000000f001';

-- ---------- 증적 (모두 목업 문서명) ----------
CREATE TEMP TABLE pilot_evidence (code text, title text, type text, description text, uploader uuid, approver uuid, status text, uploaded date, approved date);
INSERT INTO pilot_evidence VALUES
  ('EV-0001','[목업] 제품 보안 개발 프로세스 v1','procedure','보안 개발 단계·역할·산출물 정의',              '00000000-0000-0000-0000-0000000c0004','00000000-0000-0000-0000-0000000c0001','approved',DATE '2026-12-10',DATE '2026-12-12'),
  ('EV-0002','[목업] 스위치 위협 모델 v1','design','관리 평면·제어 평면·데이터 평면 위협 분석 (STRIDE)',   '00000000-0000-0000-0000-0000000c0002','00000000-0000-0000-0000-0000000c0001','approved',DATE '2026-12-15',DATE '2026-12-17'),
  ('EV-0003','[목업] 보안 요구사항 명세 v1','spec','SL-2 목표 보안 기능 요구사항 목록',                 '00000000-0000-0000-0000-0000000c0002','00000000-0000-0000-0000-0000000c0004','approved',DATE '2026-12-18',DATE '2026-12-20'),
  ('EV-0004','[목업] 시큐어 코딩 규칙 v1','procedure','펌웨어 C 코드 시큐어 코딩 규칙과 정적 분석 기준', '00000000-0000-0000-0000-0000000c0002','00000000-0000-0000-0000-0000000c0001','approved',DATE '2026-12-20',DATE '2026-12-22'),
  ('EV-0005','[목업] 취약점 처리 절차 v1','procedure','취약점 접수·평가·조치·공지 절차',               '00000000-0000-0000-0000-0000000c0001','00000000-0000-0000-0000-0000000c0004','approved',DATE '2026-12-05',DATE '2026-12-08'),
  ('EV-0006','[목업] 관리 계정·인증 설계 v1','design','로컬 계정, 역할, 비밀번호 정책, RADIUS·TACACS+ 연동 설계','00000000-0000-0000-0000-0000000c0002','00000000-0000-0000-0000-0000000c0001','approved',DATE '2026-12-22',DATE '2026-12-26'),
  ('EV-0007','[목업] 관리 인터페이스 접근 제어 설계 v1','design','웹·SSH·SNMPv3 권한 집행, 원격 세션 제한','00000000-0000-0000-0000-0000000c0002','00000000-0000-0000-0000-0000000c0001','approved',DATE '2026-12-28',DATE '2026-12-30'),
  ('EV-0008','[목업] 펌웨어 서명·무결성 검증 설계 v1','design','이미지 서명, 부팅 시 검증, 업데이트 무결성','00000000-0000-0000-0000-0000000c0002',NULL,'pending',DATE '2027-01-08',NULL),
  ('EV-0009','[목업] 퍼징 테스트 계획 v1','test_plan','관리 인터페이스와 L2 프로토콜(LLDP·STP·IGMP) 퍼징 범위', '00000000-0000-0000-0000-0000000c0003',NULL,'pending',DATE '2027-01-10',NULL),
  ('EV-0010','[목업] 서비스 거부 내성 시험 결과 v1','test_report','브로드캐스트 폭주·관리 평면 부하 시험 결과','00000000-0000-0000-0000-0000000c0003','00000000-0000-0000-0000-0000000c0001','approved',DATE '2027-01-05',DATE '2027-01-07'),
  ('EV-0011','[목업] 설계 보안 검토 회의록 2027-01','record','위협 모델 대비 설계 검토 결과와 조치 항목','00000000-0000-0000-0000-0000000c0004',NULL,'draft',DATE '2027-01-12',NULL),
  ('EV-0012','[목업] 보안 교육 이수 기록 2026','record','펌웨어·검증 담당 보안 교육 이수 현황',          '00000000-0000-0000-0000-0000000c0004','00000000-0000-0000-0000-0000000c0001','approved',DATE '2026-12-01',DATE '2026-12-03');

INSERT INTO evidence (organization_id, code, title, type, description, created_by)
SELECT '00000000-0000-0000-0000-00000000f001', code, title, type, description, uploader FROM pilot_evidence;

INSERT INTO evidence_version (organization_id, evidence_id, version, blob_path, sha256, uploaded_by, uploaded_at, approval_status)
SELECT e.organization_id, e.id, 1, 'pilot-mock/' || s.code || '/v1.pdf', encode(sha256(convert_to('pilot-' || s.code || '-v1', 'UTF8')), 'hex'),
       s.uploader, s.uploaded::timestamptz, s.status
  FROM pilot_evidence s JOIN evidence e ON e.code = s.code AND e.organization_id = '00000000-0000-0000-0000-00000000f001';

INSERT INTO review_step (organization_id, evidence_version_id, stage, actor_member_id, decision, at)
SELECT ev.organization_id, ev.id, 'submit', s.uploader, 'submitted', s.uploaded::timestamptz
  FROM pilot_evidence s
  JOIN evidence e ON e.code = s.code AND e.organization_id = '00000000-0000-0000-0000-00000000f001'
  JOIN evidence_version ev ON ev.evidence_id = e.id
 WHERE s.status IN ('pending','approved');
INSERT INTO review_step (organization_id, evidence_version_id, stage, actor_member_id, decision, at)
SELECT ev.organization_id, ev.id, 'approve', s.approver, 'approved', s.approved::timestamptz
  FROM pilot_evidence s
  JOIN evidence e ON e.code = s.code AND e.organization_id = '00000000-0000-0000-0000-00000000f001'
  JOIN evidence_version ev ON ev.evidence_id = e.id
 WHERE s.status = 'approved';

CREATE TEMP TABLE pilot_link (evidence_code text, target_code text, control_code text);
INSERT INTO pilot_link VALUES
  ('EV-0001','P-SDLA','SM-1'),('EV-0001','P-SDLA','SM-2'),('EV-0001','P-SDLA','SM-3'),
  ('EV-0002','P-SDLA','SR-2'),('EV-0002','P-SDLA','SD-1'),
  ('EV-0003','P-SDLA','SR-1'),('EV-0003','P-SDLA','SD-2'),
  ('EV-0004','P-SDLA','SI-2'),
  ('EV-0005','P-SDLA','DM-1'),('EV-0005','P-SDLA','DM-2'),('EV-0005','P-SDLA','DM-3'),
  ('EV-0006','P-SWITCH-SL2','CR 1.1'),('EV-0006','P-SWITCH-SL2','CR 1.2'),('EV-0006','P-SWITCH-SL2','CR 1.3'),
  ('EV-0006','P-SWITCH-SL2','CR 1.5'),('EV-0006','P-SWITCH-SL2','CR 1.7'),
  ('EV-0007','P-SWITCH-SL2','CR 2.1'),('EV-0007','P-SWITCH-SL2','CR 3.1'),('EV-0007','P-SWITCH-SL2','CR 4.1'),
  ('EV-0008','P-SWITCH-SL2','CR 3.4'),('EV-0008','P-SDLA','SM-6'),
  ('EV-0009','P-SDLA','SVV-3'),('EV-0009','P-SWITCH-SL2','CR 3.5'),
  ('EV-0010','P-SWITCH-SL2','CR 7.1'),
  ('EV-0011','P-SDLA','SD-3'),
  ('EV-0012','P-SDLA','SM-4');

INSERT INTO evidence_link (organization_id, evidence_id, target_control_id, linked_by)
SELECT e.organization_id, e.id, tc.id, e.created_by
  FROM pilot_link l
  JOIN evidence e ON e.code = l.evidence_code AND e.organization_id = '00000000-0000-0000-0000-00000000f001'
  JOIN certification_target t ON t.code = l.target_code AND t.organization_id = e.organization_id
  JOIN control c ON c.code = l.control_code
  JOIN target_control tc ON tc.target_id = t.id AND tc.control_id = c.id;

-- 감사 로그 (해시 체인)
INSERT INTO audit_event (organization_id, actor_kind, actor_member_id, action, object_type, object_id, object_version, payload, at)
SELECT rs.organization_id, 'member', rs.actor_member_id,
       CASE rs.decision WHEN 'submitted' THEN 'evidence.submitted' ELSE 'evidence.approved' END,
       'evidence', ev.evidence_id, ev.version, jsonb_build_object('stage', rs.stage, 'mock', true), rs.at
  FROM review_step rs JOIN evidence_version ev ON ev.id = rs.evidence_version_id
 WHERE rs.organization_id = '00000000-0000-0000-0000-00000000f001'
 ORDER BY rs.at;
