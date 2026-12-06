import { apiFetch, apiFetchBlob } from './client'
import type {
  ApprovalItem,
  AuditList,
  ChainVerify,
  EvidenceDetail,
  EvidenceLinks,
  EvidenceSummary,
  ReviewAction,
  ReviewResult,
  TargetControlEvidence,
  ControlDetail,
  Dashboard,
  AuthConfig,
  LoginResponse,
  Me,
  Member,
  Product,
  ProductImportReport,
  Profile,
  Target,
  TargetControl,
  TargetControlList,
  TargetProgress,
  SchemeRules,
  Task,
} from './types'

const enc = encodeURIComponent

// ---- 인증 ----
export const loginMember = (email: string, organizationId?: string) =>
  apiFetch<LoginResponse>('/auth/dev-login', {
    method: 'POST',
    json: { email, organization_id: organizationId },
    auth: false,
  })

export const loginPlatform = (email: string) =>
  apiFetch<LoginResponse>('/auth/dev-login/platform', {
    method: 'POST',
    json: { email },
    auth: false,
  })

export const getAuthConfig = () => apiFetch<AuthConfig>('/auth/config', { auth: false })

export const loginEntra = (idToken: string, kind: 'member' | 'platform', organizationId?: string) =>
  apiFetch<LoginResponse>(kind === 'platform' ? '/auth/entra/login/platform' : '/auth/entra/login', {
    method: 'POST',
    json: kind === 'platform' ? { id_token: idToken } : { id_token: idToken, organization_id: organizationId },
    auth: false,
  })

export const acceptInvitation = (token: string, displayName?: string, idToken?: string) =>
  apiFetch<LoginResponse>('/invitations/accept', {
    method: 'POST',
    json: { token, display_name: displayName || undefined, id_token: idToken },
    auth: false,
  })

export const getMe = () => apiFetch<Me>('/me')
export const listMembers = () => apiFetch<{ items: Member[] }>('/members')

// ---- 업무 ----
export const getDashboard = () => apiFetch<Dashboard>('/dashboard')
export const listProducts = () => apiFetch<{ items: Product[] }>('/products')
export const getProduct = (ref: string) => apiFetch<Product>(`/products/${enc(ref)}`)
export const setProductCraClass = (ref: string, cra_class: string | null, basis: string) =>
  apiFetch<Product>(`/products/${enc(ref)}/cra-class`, { method: 'PUT', json: { cra_class, basis } })
export const createProduct = (body: {
  code: string
  name: string
  type: string
  component_type?: string | null
  cra_class?: string | null
  notes?: string | null
}) => apiFetch<Product>('/products', { method: 'POST', json: body })

export const importProducts = (file: File) => {
  const form = new FormData()
  form.append('file', file)
  return apiFetch<ProductImportReport>('/products/import', { method: 'POST', form })
}

export const listTargets = () => apiFetch<{ items: Target[] }>('/targets')
export const getTarget = (ref: string) => apiFetch<Target>(`/targets/${enc(ref)}`)
export const createTarget = (body: {
  code: string
  name?: string | null
  product?: string | null
  profile_id: string
  scheme: string
  target_level?: number | null
  cert_body?: string | null
  prerequisite?: string | null
}) => apiFetch<Target>('/targets', { method: 'POST', json: body })
/** 스킴 규칙(서버 scheme_rules.py가 단일 출처, 버전·조회일 포함) */
export const getSchemeRules = () => apiFetch<SchemeRules>('/scheme-rules')

export const patchTarget = (
  ref: string,
  body: {
    cert_body?: string | null
    cert_no?: string | null
    valid_until?: string | null
    status?: string
  },
) => apiFetch<Target>(`/targets/${enc(ref)}`, { method: 'PATCH', json: body })

export const getTargetProgress = (ref: string) =>
  apiFetch<TargetProgress>(`/targets/${enc(ref)}/progress`)

export const listTargetControls = (ref: string, query: { group?: string; gap?: boolean } = {}) =>
  apiFetch<TargetControlList>(`/targets/${enc(ref)}/controls`, {
    query: { group: query.group, gap: query.gap ? true : undefined, limit: 1000 },
  })

export const getTargetControl = (id: string) =>
  apiFetch<TargetControl>(`/target-controls/${enc(id)}`)

export const patchTargetControl = (
  id: string,
  body: { status?: string; owner_member_id?: string | null; due_date?: string | null },
) => apiFetch<TargetControl>(`/target-controls/${enc(id)}`, { method: 'PATCH', json: body })

export const decideExclusion = (
  id: string,
  action: 'request' | 'approve' | 'reject',
  reason: string,
  basis?: 'not_applicable' | 'scope',
) =>
  apiFetch<TargetControl>(`/target-controls/${enc(id)}/exclusion`, {
    method: 'POST',
    json: basis ? { action, reason, basis } : { action, reason },
  })

export const listTasks = (query: { target?: string; target_control_id?: string }) =>
  apiFetch<{ items: Task[] }>('/tasks', { query })

export const createTask = (body: {
  target: string
  target_control_id?: string | null
  title: string
  assignee_member_id?: string | null
  due_date?: string | null
}) => apiFetch<Task>('/tasks', { method: 'POST', json: body })

export const patchTask = (id: string, body: { done?: boolean }) =>
  apiFetch<Task>(`/tasks/${enc(id)}`, { method: 'PATCH', json: body })

// ---- 카탈로그 ----
export const getControl = (code: string, catalog?: string) =>
  apiFetch<ControlDetail>(`/controls/${enc(code)}`, { query: { catalog } })

export const listProfiles = () => apiFetch<{ items: Profile[] }>('/profiles')

export const importCatalog = (source: string, version: string, file: File) => {
  const form = new FormData()
  form.append('source', source)
  form.append('version', version)
  form.append('file', file)
  return apiFetch<{
    catalog: string
    version: string
    total: number
    created: number
    updated: number
  }>('/catalog/import', { method: 'POST', form })
}

export const publishProfile = (body: {
  name: string
  kind: string
  standard: string
  target_level?: number | null
  version: string
  source_profile_id?: string | null
  items?: { control_code: string }[]
  publish: boolean
}) => apiFetch<Profile>('/profiles', { method: 'POST', json: body })

// ---- 증적 ----
export const listEvidence = (query: {
  q?: string
  status?: string
  limit?: number
  offset?: number
}) => apiFetch<{ items: EvidenceSummary[]; limit: number; offset: number }>('/evidence', { query })

export const getEvidence = (ref: string) => apiFetch<EvidenceDetail>(`/evidence/${enc(ref)}`)

export const createEvidence = (meta: {
  title: string
  type: string
  description?: string
  file: File
}) => {
  const form = new FormData()
  form.append('title', meta.title)
  form.append('type', meta.type)
  if (meta.description) form.append('description', meta.description)
  form.append('file', meta.file)
  return apiFetch<EvidenceDetail>('/evidence', { method: 'POST', form })
}

export const addEvidenceVersion = (ref: string, file: File) => {
  const form = new FormData()
  form.append('file', file)
  return apiFetch<EvidenceDetail>(`/evidence/${enc(ref)}/versions`, { method: 'POST', form })
}

export const getEvidenceLinks = (ref: string) =>
  apiFetch<EvidenceLinks>(`/evidence/${enc(ref)}/links`)

export const linkEvidence = (ref: string, body: { target: string; control_codes: string[] }) =>
  apiFetch<EvidenceLinks>(`/evidence/${enc(ref)}/links`, { method: 'POST', json: body })

export const unlinkEvidence = (ref: string, targetControlIds: string[]) => {
  const qs = targetControlIds.map((id) => `target_control_id=${enc(id)}`).join('&')
  return apiFetch<EvidenceLinks>(`/evidence/${enc(ref)}/links?${qs}`, { method: 'DELETE' })
}

export const listTargetControlEvidence = (targetControlId: string) =>
  apiFetch<TargetControlEvidence>(`/target-controls/${enc(targetControlId)}/evidence`)

export const reviewVersion = (versionId: string, action: ReviewAction, comment?: string) =>
  apiFetch<ReviewResult>(`/evidence-versions/${enc(versionId)}/review`, {
    method: 'POST',
    json: comment ? { action, comment } : { action },
  })

export const downloadVersionFile = (versionId: string) =>
  apiFetchBlob(`/evidence-versions/${enc(versionId)}/file`)

// ---- 감사 ----
export interface AuditFilter {
  object_type?: string
  object_id?: string
  action?: string
  since?: string
  until?: string
}

export const listAudit = (f: AuditFilter, limit: number, offset: number) =>
  apiFetch<AuditList>('/audit', { query: { ...f, limit, offset } })

export const exportAuditCsv = (f: AuditFilter) => apiFetchBlob('/audit/export', { query: { ...f } })
export const verifyAuditChain = () => apiFetch<ChainVerify>('/audit/verify')

export const listApprovals = (query: { evidence?: string; decision?: string; limit?: number }) =>
  apiFetch<{ items: ApprovalItem[]; limit: number; offset: number }>('/audit/approvals', { query })

export const exportApprovalsCsv = (query: { evidence?: string; decision?: string } = {}) =>
  apiFetchBlob('/audit/approvals/export', { query })

// ---- 플랫폼 ----
export const grantOperator = (email: string) =>
  apiFetch<{ id: string; email: string; role: string }>('/platform/roles', {
    method: 'POST',
    json: { email, role: 'operator' },
  })

export const revokeOperator = (email: string) =>
  apiFetch<{ email: string; role: string; revoked: number }>('/platform/roles', {
    method: 'DELETE',
    query: { email, role: 'operator' },
  })
