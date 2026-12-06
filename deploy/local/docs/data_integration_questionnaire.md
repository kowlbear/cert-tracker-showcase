# 데이터 통합 질문지 (파일럿 회사용)

화면 시연을 본 뒤, 귀사의 실제 인증 준비 자료를 이 앱에 어떻게 넣을지 정하기 위한 질문입니다. 지금 설치판의 데이터는 목업이며, 가져오기 기능은 아직 없습니다. 답을 받은 뒤 방식을 정합니다. 모르는 항목은 "모름"으로 두셔도 됩니다. 실제 자료나 개인정보는 이 질문지에 적지 마시고 형식과 규모만 알려 주세요.

## 1. 지금 자료는 어디에 있나요

1. 인증 준비 상황(요구사항별 진행)을 지금 어디에 기록하나요? (엑셀, 사내 위키, 이슈 트래커, 문서 파일, 기타)
2. 그 자료의 형식은? (xlsx, csv, docx, pdf, 웹 페이지, 기타) 파일 개수와 대략의 크기는?
3. 한 곳에 모여 있나요, 팀·제품별로 흩어져 있나요?
4. 자료를 최신으로 유지하는 사람은 누구이고, 마지막 갱신은 언제였나요?

## 2. 요구사항 대응표

1. 인증 요구사항(코드 단위)과 귀사의 활동·산출물을 이어 둔 대응표(매트릭스)가 있나요?
2. 있다면 요구사항을 어떤 이름·번호로 부르나요? (표준의 코드 번호만 쓰는지, 자체 번호가 있는지)
3. 요구사항마다 담당자, 상태(미착수·진행·완료·제외), 목표 수준, 기한을 기록하나요? 제외한다면 사유도 기록하나요?
4. 인증 목표(제품·범위·목표 수준)는 몇 개이고, 제품과 어떻게 묶여 있나요?

## 3. 증적(근거 문서)

1. 증적 파일의 종류는? (절차서, 설계 문서, 시험 계획·결과, 회의록, 기록물 등)
2. 파일 형식과 개수, 가장 큰 파일의 크기는?
3. 버전은 어떻게 관리하나요? (파일명, 문서 관리 시스템, 저장소) 승인된 버전을 구분하나요?
4. 증적마다 유효 기간(만료일)이 있나요?
5. 증적이 어떤 요구사항에 쓰이는지 연결해 둔 기록이 있나요?

## 4. 담당과 승인 흐름

1. 증적을 올리는 사람, 검토하는 사람, 승인하는 사람은 각각 누구(어떤 역할)인가요?
2. 작성자와 승인자를 분리해야 하나요? 소규모 팀이라 겸임하는 경우가 있나요?
3. 승인 이력(누가 언제 승인·반려했는지)을 남기고 있나요? 어디에?
4. 요구사항을 "해당 없음"으로 제외할 때 누가 승인하나요?

## 5. 갱신 주기

1. 진행 상태는 얼마나 자주 바뀌나요? (매일, 주간, 월간)
2. 외부 심사·인증 기관과의 일정(기한)은 어떻게 관리하나요?
3. 자료가 바뀔 때마다 이 앱에 반영하려면 어느 정도 주기가 현실적인가요?

## 6. 반출·보안 제약

1. 인증 자료를 사내 밖으로 반출할 수 있나요? (클라우드 저장, 외부 서비스 사용 가능 여부)
2. 외부로 나갈 수 없다면 사내 서버 설치가 필요한가요? 사용 가능한 환경은? (Windows, Linux, 가상 머신, 컨테이너)
3. 자료의 보안 등급이나 마스킹이 필요한 항목이 있나요? (고객사명, 제품 코드, 개인정보)
4. 접근 기록(감사)과 보존 기간에 대한 사내 규정이 있나요?

## 7. 계정 체계

1. 직원 계정은 어떤 체계인가요? (Microsoft Entra ID, 사내 AD, Google, 기타)
2. 이 앱에 로그인할 사람은 몇 명이고, 역할(관리자·편집자·열람자) 구분은 어떻게 하고 싶나요?
3. 외부 협력사나 심사원에게 열람 권한을 줄 필요가 있나요?

## 8. 원하는 가져오기 방식

다음 중 선호하는 방식과 이유를 알려 주세요(복수 선택 가능).

- [ ] A. 양식 파일(CSV·엑셀)을 채워 한 번에 올리기. 초안은 `import_templates/`에 있습니다.
- [ ] B. 기존 시스템(이슈 트래커, 문서 관리 시스템)과 주기적으로 자동 연동
- [ ] C. 화면에서 직접 입력하며 시작(초기 자료는 소량)
- [ ] D. 증적 파일 폴더를 지정해 일괄 등록
- [ ] E. 기타:

그 외 이 앱이 해결해 주었으면 하는 가장 큰 불편이나 빠진 기능이 있으면 적어 주세요.

---

## 부록. CSV 양식 초안과 데이터베이스 열의 대응표

양식은 `import_templates/` 아래 3종이며 머리글과 가상 예시 1~2행만 있습니다. 예시 값은 모두 가상입니다. 요구사항은 코드(번호)로만 지칭하며 표준 본문은 넣지 않습니다. 아래 대응은 `db/schema.sql`의 열 기준입니다. 열 이름은 양식이 확정되면 바뀔 수 있습니다.

### requirement_status.csv (요구사항 상태) → `target_control`

| CSV 열 | DB 열 | 설명 |
| --- | --- | --- |
| target_code | `certification_target.code` | 인증 목표 코드 (target_id로 해석) |
| control_code | `control.code` | 요구사항 코드 (예: SM-1, CR 1.1). control_id로 해석 |
| applicable | `target_control.applicable` | 해당 여부 (true/false) |
| exclusion_reason | `target_control.exclusion_reason` | 제외 사유 (제외일 때 필수) |
| level_target | `target_control.level_target` | 목표 수준 |
| level_achieved | `target_control.level_achieved` | 달성 수준 |
| status | `target_control.status` | not_started / in_progress / done / excluded |
| owner_email | `member.email` | 담당자 (owner_member_id로 해석) |
| due_date | `target_control.due_date` | 기한 (YYYY-MM-DD) |

### evidence_list.csv (증적 목록) → `evidence`, `evidence_version`, `evidence_link`

| CSV 열 | DB 열 | 설명 |
| --- | --- | --- |
| evidence_code | `evidence.code` | 증적 번호 (예: EV-0001) |
| title | `evidence.title` | 제목 |
| type | `evidence.type` | procedure, design, test_report, record 등 |
| description | `evidence.description` | 설명 |
| expiry_date | `evidence.expiry_date` | 유효 기간 만료일 |
| version | `evidence_version.version` | 버전 번호 |
| file_name | `evidence_version.blob_path`의 파일명 부분 | 저장 경로는 앱이 회사별로 정함. sha256은 업로드 시 서버가 계산 |
| uploaded_by_email | `member.email` | 올린 사람 (uploaded_by로 해석) |
| uploaded_at | `evidence_version.uploaded_at` | 올린 날짜 |
| approval_status | `evidence_version.approval_status` | draft / pending / approved / rejected |
| linked_target_code | `certification_target.code` | 연결 대상 목표 (evidence_link 해석용) |
| linked_control_code | `control.code` | 연결 대상 요구사항 (evidence_link 해석용) |

### members.csv (구성원) → `member`

| CSV 열 | DB 열 | 설명 |
| --- | --- | --- |
| email | `member.email` | 이메일 (회사 안에서 유일) |
| display_name | `member.display_name` | 표시 이름 |
| org_role | `member.org_role` | admin / editor / viewer |
| identity_provider | `member.identity_provider` | 로그인 방식 (기본 email_invite) |

가져올 때 승인 이력(`review_step`)과 감사 기록(`audit_event`)은 앱 규칙상 추가만 가능하므로, 양식으로 과거 승인 이력을 직접 넣을지는 의견을 받은 뒤 정합니다.
