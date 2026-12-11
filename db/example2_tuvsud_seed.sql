-- =====================================================================
-- 예시 2 시드: TÜV SÜD 자체 인증 경로로 추적하는 가상 회사 (ADR-017)
-- 실행 순서: schema(alembic upgrade head) → demo_seed.sql(카탈로그·기준선 포함) → example2_tuvsud_seed.sql
--   sh db/seed.sh example2   또는   psql -v ON_ERROR_STOP=1 -f db/example2_tuvsud_seed.sql   (마이그레이션 계정)
-- 시점 가정: 2027-05 중순. 4-1 문서 검토가 진행 중이고, 4-2 하드웨어 항목(보안 부팅·디버그 포트)이 남아 있다.
--
-- ⚠ 예시 데이터 주의
--   - 회사·제품(NS-500)·구성원·진척·증적·승인 기록은 모두 가상이다. 실존 제품이나 실제 인증 상태와 무관하다.
--   - TÜV SÜD 절차 단계(견적 → 계약·착수 확인서 → 문서 검토 → 인터뷰 → 현장 입회 시험 → 보고서 → 인증서·마크 →
--     연간 사후 심사)와 4-1 성숙도 2 프로파일(PPP 15002C:2024)은 2026-12-11에 확인한 공개 정보 기준이다.
--     인증서 번호는 넣지 않는다(실제 번호처럼 보이지 않게).
--   - 구성원은 자리표시자다(@example2.example).
-- 데모 시드(평가 세트 기준 데이터)와 회사가 다르므로 평가 수치(20.8%, 38.3% 등)는 바뀌지 않는다.
-- =====================================================================

-- ---------- 회사·구성원 ----------
INSERT INTO organization (id, name, role_profiles) VALUES
  ('00000000-0000-0000-0000-000000007001', '예시 2: TÜV SÜD 스킴 (가상)', ARRAY['manufacturer_ot']);

INSERT INTO member (id, organization_id, email, display_name, org_role, joined_at) VALUES
  ('00000000-0000-0000-0000-000000070001','00000000-0000-0000-0000-000000007001','e2-admin@example2.example', '예시2 관리자','admin',  now()),
  ('00000000-0000-0000-0000-000000070002','00000000-0000-0000-0000-000000007001','e2-fw@example2.example',    '펌웨어 담당', 'editor', now()),
  ('00000000-0000-0000-0000-000000070003','00000000-0000-0000-0000-000000007001','e2-hw@example2.example',    '하드웨어 담당','editor', now()),
  ('00000000-0000-0000-0000-000000070004','00000000-0000-0000-0000-000000007001','e2-qa@example2.example',    '검증 담당',   'editor', now()),
  ('00000000-0000-0000-0000-000000070005','00000000-0000-0000-0000-000000007001','e2-pm@example2.example',    '인증 PM',     'editor', now()),
  ('00000000-0000-0000-0000-000000070006','00000000-0000-0000-0000-000000007001','e2-viewer@example2.example','경영 열람',   'viewer', now());

-- ---------- 제품·인증 목표 ----------
INSERT INTO product (organization_id, code, name, type, component_type, notes) VALUES
  ('00000000-0000-0000-0000-000000007001', 'NS-500', 'NS-500 L2 관리형 보안 스위치 (가상)', 'digital_product', 'NDR',
   '[예시] 가상 제품: DIN 레일형 L2 관리형 스위치, VLAN, 링 이중화, 웹·SSH·SNMPv3 관리, 무선 없음. '
   || '인증 경로는 TÜV SÜD 자체 인증(TÜV SÜD Product Service 마크)');

INSERT INTO certification_target (organization_id, code, name, product_id, profile_id, standard, scheme, target_level, cert_body)
VALUES
  ('00000000-0000-0000-0000-000000007001', 'E2-SDL', '[예시] 보안 개발 수명주기 (4-1 ML-2, TÜV SÜD 자체 인증)', NULL,
   (SELECT id FROM profile WHERE standard = 'IEC62443-4-1'), 'IEC62443-4-1', 'TUVSUD_mark', 2,
   'TÜV SÜD Product Service (4-1 ML-2 프로파일 PPP 15002C:2024)'),
  ('00000000-0000-0000-0000-000000007001', 'E2-NS500-SL2', '[예시] NS-500 구성요소 인증 (4-2 SL-2, TÜV SÜD 자체 인증)',
   (SELECT id FROM product WHERE code = 'NS-500' AND organization_id = '00000000-0000-0000-0000-000000007001'),
   (SELECT id FROM profile WHERE standard = 'IEC62443-4-2'), 'IEC62443-4-2', 'TUVSUD_mark', 2,
   'TÜV SÜD Product Service (4-1 + 4-2 제품 인증서)');

-- 4-2 제품 목표의 선행 4-1 개발 프로세스 목표 (TÜV SÜD 제품 인증서는 4-1을 함께 평가, ADR-017)
UPDATE certification_target
   SET prerequisite_target_id = (SELECT id FROM certification_target
                                  WHERE code = 'E2-SDL' AND organization_id = '00000000-0000-0000-0000-000000007001')
 WHERE code = 'E2-NS500-SL2' AND organization_id = '00000000-0000-0000-0000-000000007001';

INSERT INTO target_control (organization_id, target_id, control_id, level_target, level_achieved)
SELECT t.organization_id, t.id, pc.control_id, t.target_level, 1
  FROM certification_target t JOIN profile_control pc ON pc.profile_id = t.profile_id
 WHERE t.organization_id = '00000000-0000-0000-0000-000000007001';

-- ---------- 요구사항 상태 (2027-05 중순 가정) ----------
CREATE TEMP TABLE e2_status (target_code text, control_code text, status text, due date, owner uuid);
INSERT INTO e2_status VALUES
  -- E2-SDL 완료 22건
  ('E2-SDL','SM-1','done',NULL,'00000000-0000-0000-0000-000000070005'),('E2-SDL','SM-2','done',NULL,'00000000-0000-0000-0000-000000070005'),
  ('E2-SDL','SM-3','done',NULL,'00000000-0000-0000-0000-000000070005'),('E2-SDL','SM-4','done',NULL,'00000000-0000-0000-0000-000000070005'),
  ('E2-SDL','SM-5','done',NULL,'00000000-0000-0000-0000-000000070005'),('E2-SDL','SM-6','done',NULL,'00000000-0000-0000-0000-000000070002'),
  ('E2-SDL','SM-7','done',NULL,'00000000-0000-0000-0000-000000070005'),('E2-SDL','SM-8','done',NULL,'00000000-0000-0000-0000-000000070005'),
  ('E2-SDL','SR-1','done',NULL,'00000000-0000-0000-0000-000000070002'),('E2-SDL','SR-2','done',NULL,'00000000-0000-0000-0000-000000070002'),
  ('E2-SDL','SR-3','done',NULL,'00000000-0000-0000-0000-000000070002'),('E2-SDL','SD-1','done',NULL,'00000000-0000-0000-0000-000000070002'),
  ('E2-SDL','SD-2','done',NULL,'00000000-0000-0000-0000-000000070002'),('E2-SDL','SD-3','done',NULL,'00000000-0000-0000-0000-000000070002'),
  ('E2-SDL','SI-1','done',NULL,'00000000-0000-0000-0000-000000070002'),('E2-SDL','SI-2','done',NULL,'00000000-0000-0000-0000-000000070002'),
  ('E2-SDL','SVV-1','done',NULL,'00000000-0000-0000-0000-000000070004'),('E2-SDL','DM-1','done',NULL,'00000000-0000-0000-0000-000000070001'),
  ('E2-SDL','DM-2','done',NULL,'00000000-0000-0000-0000-000000070001'),('E2-SDL','DM-3','done',NULL,'00000000-0000-0000-0000-000000070001'),
  ('E2-SDL','SUM-1','done',NULL,'00000000-0000-0000-0000-000000070002'),('E2-SDL','SG-1','done',NULL,'00000000-0000-0000-0000-000000070005'),
  -- E2-SDL 진행 중·예정 10건 (문서 검토 대응 기간)
  ('E2-SDL','SM-9',  'in_progress',DATE '2027-05-21','00000000-0000-0000-0000-000000070005'),
  ('E2-SDL','SR-4',  'in_progress',DATE '2027-05-24','00000000-0000-0000-0000-000000070002'),
  ('E2-SDL','SD-4',  'in_progress',DATE '2027-05-26','00000000-0000-0000-0000-000000070002'),
  ('E2-SDL','SVV-2', 'in_progress',DATE '2027-05-28','00000000-0000-0000-0000-000000070004'),
  ('E2-SDL','SVV-3', 'in_progress',DATE '2027-06-04','00000000-0000-0000-0000-000000070004'),
  ('E2-SDL','DM-4',  'in_progress',DATE '2027-05-31','00000000-0000-0000-0000-000000070001'),
  ('E2-SDL','SUM-2', 'in_progress',DATE '2027-06-07','00000000-0000-0000-0000-000000070002'),
  ('E2-SDL','SG-2',  'not_started',DATE '2027-06-11','00000000-0000-0000-0000-000000070005'),
  ('E2-SDL','SVV-4', 'not_started',DATE '2027-06-14','00000000-0000-0000-0000-000000070004'),
  ('E2-SDL','SUM-3', 'not_started',DATE '2027-06-16','00000000-0000-0000-0000-000000070002'),
  -- E2-NS500-SL2 완료 14건
  ('E2-NS500-SL2','CR 1.1','done',NULL,'00000000-0000-0000-0000-000000070002'),('E2-NS500-SL2','CR 1.2','done',NULL,'00000000-0000-0000-0000-000000070002'),
  ('E2-NS500-SL2','CR 1.3','done',NULL,'00000000-0000-0000-0000-000000070002'),('E2-NS500-SL2','CR 1.5','done',NULL,'00000000-0000-0000-0000-000000070002'),
  ('E2-NS500-SL2','CR 1.7','done',NULL,'00000000-0000-0000-0000-000000070002'),('E2-NS500-SL2','CR 1.11','done',NULL,'00000000-0000-0000-0000-000000070002'),
  ('E2-NS500-SL2','CR 2.1','done',NULL,'00000000-0000-0000-0000-000000070002'),('E2-NS500-SL2','CR 2.8','done',NULL,'00000000-0000-0000-0000-000000070002'),
  ('E2-NS500-SL2','CR 2.11','done',NULL,'00000000-0000-0000-0000-000000070002'),('E2-NS500-SL2','CR 3.1','done',NULL,'00000000-0000-0000-0000-000000070002'),
  ('E2-NS500-SL2','CR 3.5','done',NULL,'00000000-0000-0000-0000-000000070004'),('E2-NS500-SL2','CR 4.1','done',NULL,'00000000-0000-0000-0000-000000070002'),
  ('E2-NS500-SL2','CR 7.1','done',NULL,'00000000-0000-0000-0000-000000070004'),('E2-NS500-SL2','CR 7.6','done',NULL,'00000000-0000-0000-0000-000000070002'),
  -- E2-NS500-SL2 진행 중·예정 8건 (하드웨어 항목이 남아 있음)
  ('E2-NS500-SL2','CR 3.4',  'in_progress',DATE '2027-06-18','00000000-0000-0000-0000-000000070002'),
  ('E2-NS500-SL2','NDR 3.14','in_progress',DATE '2027-07-02','00000000-0000-0000-0000-000000070003'),
  ('E2-NS500-SL2','NDR 2.13','in_progress',DATE '2027-06-25','00000000-0000-0000-0000-000000070003'),
  ('E2-NS500-SL2','NDR 3.12','in_progress',DATE '2027-07-09','00000000-0000-0000-0000-000000070003'),
  ('E2-NS500-SL2','CR 1.8',  'in_progress',DATE '2027-06-11','00000000-0000-0000-0000-000000070002'),
  ('E2-NS500-SL2','NDR 3.10','not_started',DATE '2027-07-16','00000000-0000-0000-0000-000000070002'),
  ('E2-NS500-SL2','CR 7.3',  'not_started',DATE '2027-07-23','00000000-0000-0000-0000-000000070004'),
  ('E2-NS500-SL2','CR 7.4',  'not_started',DATE '2027-07-23','00000000-0000-0000-0000-000000070004');

UPDATE target_control tc
   SET status = s.status, due_date = s.due, owner_member_id = s.owner,
       level_achieved = CASE WHEN s.status = 'done' THEN tc.level_target ELSE 1 END
  FROM e2_status s, certification_target t, control c
 WHERE t.id = tc.target_id AND c.id = tc.control_id AND t.code = s.target_code AND c.code = s.control_code
   AND t.organization_id = '00000000-0000-0000-0000-000000007001';

-- 제외 1건: 유선 스위치라 무선 기능 없음 (해당 없음 제외만 허용, 범위 축소 제외는 TÜV SÜD 규칙 확인 전까지 막음)
UPDATE target_control tc
   SET applicable = false, status = 'excluded', exclusion_basis = 'not_applicable',
       exclusion_reason = '[예시] 유선 L2 스위치로 무선 인터페이스 없음 (예시 하드웨어 사양서 E2-HW-SPEC v2)',
       exclusion_requested_by = '00000000-0000-0000-0000-000000070003',
       exclusion_approved_by  = '00000000-0000-0000-0000-000000070001'
  FROM certification_target t, control c
 WHERE t.id = tc.target_id AND c.id = tc.control_id AND t.code = 'E2-NS500-SL2' AND c.code = 'CR 2.2'
   AND t.organization_id = '00000000-0000-0000-0000-000000007001';

-- ---------- TÜV SÜD 절차 단계 (마일스톤 과업) ----------
CREATE TEMP TABLE e2_task (target_code text, title text, assignee uuid, start_d date, due_d date, milestone boolean, done date);
INSERT INTO e2_task VALUES
  ('E2-SDL',       '[예시] TÜV SÜD 1단계: 문의·견적 (범위 4-1 ML-2 + 4-2 SL-2 전달)',         '00000000-0000-0000-0000-000000070005', DATE '2026-12-14', DATE '2027-01-15', true,  DATE '2027-01-12'),
  ('E2-SDL',       '[예시] TÜV SÜD 2단계: 계약·인증 절차 착수 확인서 수령',                   '00000000-0000-0000-0000-000000070005', DATE '2027-01-18', DATE '2027-02-26', true,  DATE '2027-02-24'),
  ('E2-SDL',       '[예시] TÜV SÜD 3단계: 4-1 문서 검토 대응',                               '00000000-0000-0000-0000-000000070005', DATE '2027-04-12', DATE '2027-05-28', true,  NULL),
  ('E2-SDL',       '[예시] TÜV SÜD 4단계: 인터뷰 (개발·검증·보안 담당)',                      '00000000-0000-0000-0000-000000070005', DATE '2027-06-07', DATE '2027-06-18', true,  NULL),
  ('E2-NS500-SL2', '[예시] TÜV SÜD 5단계: 4-2 현장 입회 시험',                                '00000000-0000-0000-0000-000000070004', DATE '2027-08-02', DATE '2027-08-27', true,  NULL),
  ('E2-NS500-SL2', '[예시] TÜV SÜD 6단계: 시험·심사 보고서 수령',                             '00000000-0000-0000-0000-000000070005', DATE '2027-09-01', DATE '2027-10-08', true,  NULL),
  ('E2-NS500-SL2', '[예시] TÜV SÜD 7단계: 인증서 발행·마크 사용 시작 (유효 최대 약 3년)',      '00000000-0000-0000-0000-000000070005', DATE '2027-10-11', DATE '2027-11-05', true,  NULL),
  ('E2-NS500-SL2', '[예시] TÜV SÜD 8단계: 1차 연간 사후 심사',                                '00000000-0000-0000-0000-000000070005', DATE '2028-10-02', DATE '2028-11-03', true,  NULL),
  ('E2-NS500-SL2', '[예시] TÜV SÜD에 확인: 4-1 ML-2로 4-2 제품 인증서를 받을 수 있는가',       '00000000-0000-0000-0000-000000070005', DATE '2027-05-03', DATE '2027-05-31', false, NULL),
  ('E2-NS500-SL2', '[예시] 펌웨어 버전 범위 정리 (인증서에 적을 "버전 X 이상")',               '00000000-0000-0000-0000-000000070002', DATE '2027-05-10', DATE '2027-07-30', false, NULL);

INSERT INTO task (organization_id, target_id, title, assignee_member_id, start_date, due_date, milestone, done_at, created_by)
SELECT t.organization_id, t.id, s.title, s.assignee, s.start_d, s.due_d, s.milestone, s.done::timestamptz,
       '00000000-0000-0000-0000-000000070005'
  FROM e2_task s JOIN certification_target t
    ON t.code = s.target_code AND t.organization_id = '00000000-0000-0000-0000-000000007001';

-- ---------- 증적 (모두 예시 문서명) ----------
CREATE TEMP TABLE e2_evidence (code text, title text, type text, description text, uploader uuid, approver uuid, status text, uploaded date, approved date);
INSERT INTO e2_evidence VALUES
  ('EV-0001','[예시] 보안 개발 수명주기 규정 v2','procedure','보안 개발 단계·역할·산출물, 성숙도 2 운영 기준',        '00000000-0000-0000-0000-000000070005','00000000-0000-0000-0000-000000070001','approved',DATE '2027-01-20',DATE '2027-01-22'),
  ('EV-0002','[예시] NS-500 위협 모델 v1','design','관리·제어·데이터 평면 위협 분석',                              '00000000-0000-0000-0000-000000070002','00000000-0000-0000-0000-000000070001','approved',DATE '2027-02-03',DATE '2027-02-05'),
  ('EV-0003','[예시] NS-500 보안 요구사항 명세 v1','spec','SL-2 목표 보안 기능 목록',                                '00000000-0000-0000-0000-000000070002','00000000-0000-0000-0000-000000070005','approved',DATE '2027-02-10',DATE '2027-02-12'),
  ('EV-0004','[예시] 시큐어 코딩 규칙·정적 분석 기준 v1','procedure','펌웨어 C 코드 규칙과 분석 도구 기준',          '00000000-0000-0000-0000-000000070002','00000000-0000-0000-0000-000000070001','approved',DATE '2027-02-17',DATE '2027-02-19'),
  ('EV-0005','[예시] 취약점 처리·공지 절차 v1','procedure','접수·평가·조치·공지, 보고 기한 관리',                    '00000000-0000-0000-0000-000000070001','00000000-0000-0000-0000-000000070005','approved',DATE '2027-01-25',DATE '2027-01-27'),
  ('EV-0006','[예시] 관리 계정·인증 설계 v1','design','로컬 계정, 역할, 비밀번호 정책, 로그인 실패 처리',            '00000000-0000-0000-0000-000000070002','00000000-0000-0000-0000-000000070001','approved',DATE '2027-03-03',DATE '2027-03-05'),
  ('EV-0007','[예시] 감사 로그·시간 동기화 설계 v1','design','감사 이벤트 목록, 타임스탬프',                          '00000000-0000-0000-0000-000000070002','00000000-0000-0000-0000-000000070001','approved',DATE '2027-03-10',DATE '2027-03-12'),
  ('EV-0008','[예시] 보안 부팅·서명 검증 설계 v1','design','부팅 무결성, 이미지 서명, 신뢰 루트',                     '00000000-0000-0000-0000-000000070003',NULL,'pending',DATE '2027-05-10',NULL),
  ('EV-0009','[예시] 디버그 포트 비활성화 계획 v1','design','양산 보드의 진단 인터페이스 차단 방법',                  '00000000-0000-0000-0000-000000070003',NULL,'draft',DATE '2027-05-12',NULL),
  ('EV-0010','[예시] 입력 검증·서비스 거부 시험 결과 v1','test_report','관리 인터페이스 퍼징, 브로드캐스트 폭주 시험', '00000000-0000-0000-0000-000000070004','00000000-0000-0000-0000-000000070001','approved',DATE '2027-04-14',DATE '2027-04-16'),
  ('EV-0011','[예시] TÜV SÜD 인증 절차 착수 확인서 (가상)','record','계약 뒤 받은 착수 확인서. 최종 인증서 아님',     '00000000-0000-0000-0000-000000070005','00000000-0000-0000-0000-000000070001','approved',DATE '2027-02-24',DATE '2027-02-25'),
  ('EV-0012','[예시] 보안 교육 이수 기록 2027 상반기','record','개발·검증 담당 보안 교육 이수 현황',                 '00000000-0000-0000-0000-000000070005','00000000-0000-0000-0000-000000070001','approved',DATE '2027-03-31',DATE '2027-04-02');

INSERT INTO evidence (organization_id, code, title, type, description, created_by)
SELECT '00000000-0000-0000-0000-000000007001', code, title, type, description, uploader FROM e2_evidence;

INSERT INTO evidence_version (organization_id, evidence_id, version, blob_path, sha256, uploaded_by, uploaded_at, approval_status)
SELECT e.organization_id, e.id, 1, 'example2/' || s.code || '/v1.pdf', encode(sha256(convert_to('example2-' || s.code || '-v1', 'UTF8')), 'hex'),
       s.uploader, s.uploaded::timestamptz, s.status
  FROM e2_evidence s JOIN evidence e ON e.code = s.code AND e.organization_id = '00000000-0000-0000-0000-000000007001';

INSERT INTO review_step (organization_id, evidence_version_id, stage, actor_member_id, decision, at)
SELECT ev.organization_id, ev.id, 'submit', s.uploader, 'submitted', s.uploaded::timestamptz
  FROM e2_evidence s
  JOIN evidence e ON e.code = s.code AND e.organization_id = '00000000-0000-0000-0000-000000007001'
  JOIN evidence_version ev ON ev.evidence_id = e.id
 WHERE s.status IN ('pending','approved');
INSERT INTO review_step (organization_id, evidence_version_id, stage, actor_member_id, decision, at)
SELECT ev.organization_id, ev.id, 'approve', s.approver, 'approved', s.approved::timestamptz
  FROM e2_evidence s
  JOIN evidence e ON e.code = s.code AND e.organization_id = '00000000-0000-0000-0000-000000007001'
  JOIN evidence_version ev ON ev.evidence_id = e.id
 WHERE s.status = 'approved';

CREATE TEMP TABLE e2_link (evidence_code text, target_code text, control_code text);
INSERT INTO e2_link VALUES
  ('EV-0001','E2-SDL','SM-1'),('EV-0001','E2-SDL','SM-2'),('EV-0001','E2-SDL','SM-3'),('EV-0001','E2-SDL','SM-5'),
  ('EV-0002','E2-SDL','SR-2'),('EV-0002','E2-SDL','SD-1'),
  ('EV-0003','E2-SDL','SR-1'),('EV-0003','E2-SDL','SR-3'),('EV-0003','E2-SDL','SD-2'),
  ('EV-0004','E2-SDL','SI-1'),('EV-0004','E2-SDL','SI-2'),
  ('EV-0005','E2-SDL','DM-1'),('EV-0005','E2-SDL','DM-2'),('EV-0005','E2-SDL','DM-3'),
  ('EV-0006','E2-NS500-SL2','CR 1.1'),('EV-0006','E2-NS500-SL2','CR 1.3'),('EV-0006','E2-NS500-SL2','CR 1.5'),
  ('EV-0006','E2-NS500-SL2','CR 1.7'),('EV-0006','E2-NS500-SL2','CR 1.11'),
  ('EV-0007','E2-NS500-SL2','CR 2.8'),('EV-0007','E2-NS500-SL2','CR 2.11'),
  ('EV-0008','E2-NS500-SL2','NDR 3.14'),('EV-0008','E2-NS500-SL2','CR 3.4'),('EV-0008','E2-NS500-SL2','NDR 3.12'),
  ('EV-0009','E2-NS500-SL2','NDR 2.13'),
  ('EV-0010','E2-NS500-SL2','CR 3.5'),('EV-0010','E2-NS500-SL2','CR 7.1'),('EV-0010','E2-SDL','SVV-1'),
  ('EV-0011','E2-SDL','SM-8'),
  ('EV-0012','E2-SDL','SM-4');

INSERT INTO evidence_link (organization_id, evidence_id, target_control_id, linked_by)
SELECT e.organization_id, e.id, tc.id, e.created_by
  FROM e2_link l
  JOIN evidence e ON e.code = l.evidence_code AND e.organization_id = '00000000-0000-0000-0000-000000007001'
  JOIN certification_target t ON t.code = l.target_code AND t.organization_id = e.organization_id
  JOIN control c ON c.code = l.control_code
  JOIN target_control tc ON tc.target_id = t.id AND tc.control_id = c.id;

-- 감사 로그 (해시 체인)
INSERT INTO audit_event (organization_id, actor_kind, actor_member_id, action, object_type, object_id, object_version, payload, at)
SELECT rs.organization_id, 'member', rs.actor_member_id,
       CASE rs.decision WHEN 'submitted' THEN 'evidence.submitted' ELSE 'evidence.approved' END,
       'evidence', ev.evidence_id, ev.version, jsonb_build_object('stage', rs.stage, 'example', true), rs.at
  FROM review_step rs JOIN evidence_version ev ON ev.id = rs.evidence_version_id
 WHERE rs.organization_id = '00000000-0000-0000-0000-000000007001'
 ORDER BY rs.at;
