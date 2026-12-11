// 서버 응답 형태(api/app/services/*의 실제 반환값 기준). 진척·갭 숫자는 서버 값을 그대로 쓴다.

export type OrgRole = 'admin' | 'editor' | 'viewer'
export type PlatformRole = 'developer' | 'operator'

export interface LoginResponse {
  access_token: string
  token_type: string
  expires_in: number
  member_id?: string
  organization_id?: string
  org_role?: OrgRole
  platform_roles?: PlatformRole[]
}

export interface MemberMe {
  kind: 'member'
  member_id: string
  display_name: string
  org_role: OrgRole
  organization: { id: string; name: string }
}

export interface PlatformMe {
  kind: 'platform'
  email: string
  platform_roles: PlatformRole[]
}

export type Me = MemberMe | PlatformMe

export interface Member {
  member_id: string
  display_name: string
  org_role: OrgRole
  status: 'active' | 'pending'
  email?: string
}

export interface DashboardTarget {
  target_id: string
  target_code: string
  name: string
  product_code: string | null
  product_name: string | null
  standard: string
  scheme: string
  target_level: number | null
  status: string
  total: number
  done: number
  progress_pct: number | null
  gap_count: number
  due_soon_count: number
  pending_approval_count: number
  valid_until: string | null
}

export interface DeadlineItem {
  kind: 'target_control' | 'task'
  id: string
  title: string
  control_code: string | null
  target_id: string
  target_code: string
  due_date: string
  status: string
  owner_member_id: string | null
}

export interface Dashboard {
  today: string
  deadline_window_days: number
  targets: DashboardTarget[]
  due_soon: DeadlineItem[]
  pending_approval_count: number
  pending_exclusion_count: number
}

export interface Product {
  product_id: string
  product_code: string
  name: string
  type: string
  component_type: string | null
  cra_class: string | null
  cra_class_basis?: string | null
  cra_class_decided_by?: string | null
  cra_class_decided_at?: string | null
  notes: string | null
}

export interface ProductImportReport {
  batch_id: string
  status: string
  total: number
  created: number
  failed: number
  errors: { row_no: number; code: string; error: string }[]
  replayed: boolean
}

export interface Target {
  target_id: string
  target_code: string
  name: string
  product_id: string | null
  product_code: string | null
  product_name: string | null
  profile_id: string
  standard: string
  standard_label: string
  scheme: string
  target_level: number | null
  status: string
  cert_body: string | null
  cert_no: string | null
  valid_until: string | null
  total: number
  done: number
  progress_pct: number | null
  gap_count: number
  /** 선행 4-1 목표(ADR-016 C10). 목록·상세 응답에 있다 */
  prerequisite_target_id?: string | null
  prerequisite_target_code?: string | null
  /** 지금 스킴 규칙에 맞지 않는 점(규칙 변경 전에 만든 목표 등). 거부가 아니라 알림 */
  rule_issues?: RuleIssue[]
}

export interface RuleIssue {
  code: string
  message: string
}

export interface SchemeRule {
  standards: string[] | null
  min_level: number
  scope_exclusion: boolean
  prerequisite_scheme: string | null
  /** 4-2·3-3 목표에 선행 4-1 목표가 필요한가(스킴 지정 여부와 무관) */
  prerequisite_required?: boolean
  /** 4-1 목표의 최소 성숙도(없으면 min_level) */
  process_min_level?: number | null
  /** 안내 값: 인증서 최대 유효 연수, 사후 심사 주기(개월) */
  validity_years_max?: number | null
  surveillance_months?: number | null
  note: string
}

export interface SchemeRules {
  version: string
  checked_on: string
  sources: string[]
  rules: Record<string, SchemeRule>
}

export interface GroupProgress {
  group_code: string
  group_name: string
  total: number
  done: number
  excluded: number
  progress_pct: number | null
  level_target: number | null
  level_achieved: number | null
}

export interface TargetProgress {
  target_id: string
  target_code: string
  name: string
  standard: string
  scheme: string
  target_level: number | null
  total: number
  done: number
  progress_pct: number | null
  gap_count: number
  groups: GroupProgress[]
  matrix: {
    kind: 'SL' | 'ML'
    rows: {
      group_code: string
      group_name: string
      level_target: number | null
      level_achieved: number | null
    }[]
  }
}

export interface TargetControl {
  target_control_id: string
  target_id: string
  target_code: string
  control_code: string
  group_code: string
  title_ko: string
  status: string
  applicable: boolean
  exclusion_state: 'requested' | 'excluded' | null
  exclusion_reason: string | null
  exclusion_basis?: 'not_applicable' | 'scope' | null // 상세 응답에만 있음
  owner_member_id: string | null
  due_date: string | null
  level_target: number | null
  level_achieved: number | null
  linked_evidence_count: number
  approved_evidence_count: number
}

export interface TargetControlList {
  target_id: string
  target_code: string
  total: number
  items: TargetControl[]
}

export interface Task {
  task_id: string
  target_id: string
  target_code: string
  target_control_id: string | null
  control_code: string | null
  title: string
  assignee_member_id: string | null
  start_date: string | null
  due_date: string | null
  milestone: boolean
  done_at: string | null
}

export interface RelatedControl {
  control_code: string
  catalog: string
  title_ko: string
  relation: string
  direction: string
}

export interface CompanyStatus {
  target_id: string
  target_code: string
  target_control_id: string
  status: string
  applicable: boolean
  due_date: string | null
  owner_member_id: string | null
}

export interface ControlDetail {
  control_code: string
  catalog: string
  catalog_version: string
  group_code: string
  group_name_ko: string
  title_en: string
  title_ko: string
  level_type: string
  component_scope: string
  summary_ko: string | null
  evidence_guide_ko: string | null
  related_controls: RelatedControl[]
  company_status: CompanyStatus[]
}

export interface Profile {
  id: string
  name: string
  kind: string
  standard: string
  target_level: number | null
  version: string
  published_at: string | null
  control_count: number
}

// ---- 증적·감사(api/app/services/evidence_service.py, audit_service.py 반환값 기준) ----
export type EvidenceStatus = 'draft' | 'pending' | 'approved' | 'rejected'

export interface EvidenceSummary {
  evidence_id: string
  evidence_code: string
  title: string
  type: string
  description: string | null
  current_version: number
  approval_status: EvidenceStatus
  approved_at: string | null
  link_count: number
  expiry_date: string | null
  created_by: string | null
}

export interface EvidenceVersion {
  version_id: string
  version: number
  sha256: string
  uploaded_by: string | null
  uploaded_at: string | null
  approval_status: EvidenceStatus
}

export interface EvidenceDetail extends EvidenceSummary {
  versions: EvidenceVersion[]
}

export interface EvidenceLinkRow {
  evidence_id: string
  evidence_code: string
  evidence_title: string
  target_control_id: string
  target_id: string
  target_code: string
  control_code: string
  control_title: string
  status: string
  linked_by: string | null
  linked_at: string | null
}

export interface EvidenceLinks {
  evidence_id: string
  evidence_code: string
  title: string
  current_version: number
  approval_status: EvidenceStatus
  links: EvidenceLinkRow[]
}

export interface TargetControlEvidence {
  target_control_id: string
  links: EvidenceLinkRow[]
}

export type ReviewAction = 'submit' | 'approve' | 'reject'

export interface ReviewResult {
  evidence_id: string
  evidence_code: string
  version_id: string
  version: number
  approval_status: EvidenceStatus
  reviewed_by: string
  comment: string | null
}

export interface AuditEvent {
  id: number
  at: string
  actor_kind: string
  actor_member_id: string | null
  action: string
  object_type: string
  object_id: string | null
  object_code: string | null
  object_version: number | null
  payload: Record<string, unknown>
  hash_prev: string | null
  hash: string
}

export interface AuditList {
  items: AuditEvent[]
  limit: number
  offset: number
}

export interface ChainVerify {
  valid: boolean
  total: number
  linked: number
  bad: number
  unlinked: number
  heads: number
  forks: number
  first_bad_id: number | null
  bad_ids: number[]
  timezone: string
  verified_at: string
}

export interface ApprovalItem {
  evidence_id: string
  evidence_code: string
  version: number
  version_id: string
  stage: string
  decision: 'submitted' | 'approved' | 'rejected'
  actor_member_id: string
  uploaded_by: string
  comment: string | null
  at: string
}

// ---- 인증 설정(공개) ----
export interface EntraPublicConfig {
  tenant_subdomain: string
  client_id: string
  authority: string
}
export interface AuthConfig {
  mode: 'dev' | 'entra'
  entra: EntraPublicConfig | null
  /** 사내 설치판 안내 띠. 구버전 API 응답에는 없을 수 있다 */
  demo_notice?: boolean
}
