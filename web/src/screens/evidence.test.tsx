import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EvidenceDetail, EvidenceSummary } from '../api/types'
import { extensionFor } from '../components/evidence'
import { memberMe, mockApi, renderApp, resetApiState, seedSession } from '../test-utils'

const saveBlob = vi.hoisted(() => vi.fn())
vi.mock('../lib/csv', async (orig) => ({
  ...(await orig<typeof import('../lib/csv')>()),
  saveBlob,
}))

beforeEach(() => resetApiState())
afterEach(() => vi.unstubAllGlobals())

const M1 = '00000000-0000-0000-0000-0000000000a1'
const M2 = '00000000-0000-0000-0000-0000000000a2'
const MEMBERS = {
  items: [
    { member_id: M1, display_name: '가상 작성자', org_role: 'editor', status: 'active' },
    { member_id: M2, display_name: '=가상 승인자', org_role: 'admin', status: 'active' },
  ],
}

function base(role: 'admin' | 'editor' | 'viewer') {
  seedSession({ orgRole: role })
  return {
    'GET /api/v1/me': { body: memberMe(role) },
    'GET /api/v1/members': { body: MEMBERS },
  }
}

const summary = (over: Partial<EvidenceSummary> = {}): EvidenceSummary => ({
  evidence_id: 'ev-1',
  evidence_code: 'EV-0001',
  title: '가상 절차서',
  type: 'procedure',
  description: '설명',
  current_version: 1,
  approval_status: 'draft',
  approved_at: null,
  link_count: 0,
  expiry_date: null,
  created_by: M1,
  ...over,
})

const detail = (status: EvidenceSummary['approval_status'], over: Partial<EvidenceDetail> = {}): EvidenceDetail => ({
  ...summary({ approval_status: status }),
  versions: [
    { version_id: 'ver-1', version: 1, sha256: 'a'.repeat(64), uploaded_by: M1, uploaded_at: '2026-12-10T01:02:03+00:00', approval_status: status },
  ],
  ...over,
})

const NO_LINKS = { evidence_id: 'ev-1', evidence_code: 'EV-0001', title: 't', current_version: 1, approval_status: 'draft', links: [] }
const link = (code: string) => ({
  evidence_id: 'ev-1', evidence_code: 'EV-0001', evidence_title: 't', target_control_id: `tc-${code}`, target_id: 't1',
  target_code: 'T-X', control_code: code, control_title: `${code} 제목`, status: 'in_progress', linked_by: M1, linked_at: '2026-12-10T01:00:00+00:00',
})
const EMPTY_HISTORY = { items: [], limit: 200, offset: 0 }

function detailHandlers(role: 'admin' | 'editor' | 'viewer', status: EvidenceSummary['approval_status'], extra: object = {}) {
  return {
    ...base(role),
    'GET /api/v1/evidence/EV-0001': { body: detail(status) },
    'GET /api/v1/evidence/EV-0001/links': { body: NO_LINKS },
    'GET /api/v1/audit/approvals': { body: EMPTY_HISTORY },
    'GET /api/v1/targets': { body: { items: [{ target_id: 't1', target_code: 'T-X', name: '시험 목표' }] } },
    ...extra,
  }
}

describe('증적 목록', () => {
  it('검색어·상태 필터를 쿼리로 보내고 행에 상태 배지와 현재 버전을 보인다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi({
      ...base('viewer'),
      'GET /api/v1/evidence': { body: { items: [summary({ approval_status: 'approved', current_version: 3 })], limit: 200, offset: 0 } },
    })
    renderApp('/evidence')
    const row = (await screen.findByRole('link', { name: 'EV-0001' })).closest('tr')!
    expect(within(row).getByText('승인됨')).toBeInTheDocument()
    expect(within(row).getByText('v3')).toBeInTheDocument()
    await user.type(screen.getByLabelText('검색어'), '절차')
    await user.selectOptions(screen.getByLabelText('승인 상태'), 'pending')
    await user.click(screen.getByRole('button', { name: '검색' }))
    await waitFor(() => expect(calls.some((c) => c.path.includes('status=pending'))).toBe(true))
    const last = calls.filter((c) => c.path.startsWith('/api/v1/evidence?')).at(-1)!
    expect(new URLSearchParams(last.path.split('?')[1]).get('q')).toBe('절차')
  })

  it('viewer에게는 업로드 폼이 없고 editor에게는 있다', async () => {
    mockApi({ ...base('viewer'), 'GET /api/v1/evidence': { body: { items: [], limit: 200, offset: 0 } } })
    const { unmount } = renderApp('/evidence')
    expect(await screen.findByText('조건에 맞는 증적이 없습니다.')).toBeInTheDocument()
    expect(screen.queryByRole('form', { name: '증적 업로드' })).not.toBeInTheDocument()
    unmount()
    resetApiState()
    mockApi({ ...base('editor'), 'GET /api/v1/evidence': { body: { items: [], limit: 200, offset: 0 } } })
    renderApp('/evidence')
    expect(await screen.findByRole('form', { name: '증적 업로드' })).toBeInTheDocument()
  })

  it('업로드는 multipart 필드(title, type, description, file)로 보내고 상세로 이동한다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi({
      ...base('editor'),
      'GET /api/v1/evidence': { body: { items: [], limit: 200, offset: 0 } },
      'POST /api/v1/evidence': { status: 201, body: detail('draft') },
      ...detailHandlers('editor', 'draft'),
    })
    renderApp('/evidence')
    await screen.findByRole('form', { name: '증적 업로드' })
    await user.type(screen.getByLabelText('제목'), '가상 절차서')
    await user.selectOptions(screen.getByLabelText('유형'), 'design')
    await user.type(screen.getByLabelText('설명'), '설명')
    await user.upload(screen.getByLabelText('파일'), new File(['내용'], 'a.txt', { type: 'text/plain' }))
    await user.click(screen.getByRole('button', { name: '업로드' }))
    const post = calls.find((c) => c.method === 'POST' && c.path === '/api/v1/evidence')!
    const form = post.init.body as FormData
    expect(form.get('title')).toBe('가상 절차서')
    expect(form.get('type')).toBe('design')
    expect(form.get('description')).toBe('설명')
    expect((form.get('file') as File).name).toBe('a.txt')
    expect(new Headers(post.init.headers as HeadersInit).get('Content-Type')).toBeNull()
    expect(await screen.findByRole('heading', { name: '증적 EV-0001' })).toBeInTheDocument()
  })

  it.each([
    [413, 'file_too_large', '파일이 너무 큽니다. 25MB 이하만 올릴 수 있습니다.'],
    [422, 'empty_file', '빈 파일은 올릴 수 없습니다. 내용이 있는 파일을 선택해 주세요.'],
  ])('업로드 오류 %i %s를 안내한다', async (status, code, text) => {
    const user = userEvent.setup()
    mockApi({
      ...base('editor'),
      'GET /api/v1/evidence': { body: { items: [], limit: 200, offset: 0 } },
      'POST /api/v1/evidence': { status, body: { code, message: '서버 메시지', request_id: 'r-up' } },
    })
    renderApp('/evidence')
    await screen.findByRole('form', { name: '증적 업로드' })
    await user.type(screen.getByLabelText('제목'), '제목')
    await user.upload(screen.getByLabelText('파일'), new File(['x'], 'a.txt'))
    await user.click(screen.getByRole('button', { name: '업로드' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(`${text} (요청 ID: r-up)`)
  })
})

describe('증적 상세', () => {
  it('메타데이터, 버전별 SHA-256·승인 상태, 연결 요구사항, 검토 의견을 보인다', async () => {
    mockApi(
      detailHandlers('viewer', 'approved', {
        'GET /api/v1/evidence/EV-0001/links': { body: { ...NO_LINKS, links: [link('CR 1.7')] } },
        'GET /api/v1/audit/approvals': {
          body: { items: [{ evidence_id: 'ev-1', evidence_code: 'EV-0001', version: 1, version_id: 'ver-1', stage: 'approve', decision: 'rejected', actor_member_id: M1, uploaded_by: M1, comment: '보완 필요', at: '2026-12-10T02:00:00+00:00' }], limit: 200, offset: 0 },
        },
      }),
    )
    renderApp('/evidence/EV-0001')
    expect(await screen.findByText('가상 절차서')).toBeInTheDocument()
    expect(screen.getByText('a'.repeat(64))).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'CR 1.7' })).toBeInTheDocument()
    expect(await screen.findByText(/의견: 보완 필요/)).toBeInTheDocument()
    // viewer: 쓰기 버튼 없음
    expect(screen.queryByRole('button', { name: '연결 해제' })).not.toBeInTheDocument()
    expect(screen.queryByRole('form', { name: '새 버전 추가' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '검토 요청(제출)' })).not.toBeInTheDocument()
  })

  it('파일 내려받기는 인증 헤더로 fetch한 Blob을 저장한다', async () => {
    const user = userEvent.setup()
    const save = saveBlob
    save.mockClear()
    const { fn } = mockApi(detailHandlers('viewer', 'draft', { 'GET /api/v1/evidence-versions/ver-1/file': { body: {} } }))
    renderApp('/evidence/EV-0001')
    await user.click(await screen.findByRole('button', { name: 'v1 파일 내려받기' }))
    await waitFor(() => expect(save).toHaveBeenCalled())
    const call = fn.mock.calls.find((c) => String(c[0]).includes('/file'))!
    expect(new Headers((call[1] as RequestInit).headers as HeadersInit).get('Authorization')).toBe('Bearer test-token')
    expect(save.mock.calls[0][1]).toBe('EV-0001_v1')
  })

  it('내려받는 파일 이름은 허용 유형의 고정 확장자만 붙이고 모르는 유형은 붙이지 않는다', () => {
    expect(extensionFor('application/pdf')).toBe('.pdf')
    expect(extensionFor('image/jpeg')).toBe('.jpg')
    expect(extensionFor('text/plain; charset=utf-8')).toBe('.txt')
    expect(extensionFor('application/octet-stream')).toBe('')
    expect(extensionFor('text/html')).toBe('')
  })

  it('draft면 제출 버튼, review 본문은 {action}', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi(
      detailHandlers('editor', 'draft', {
        'POST /api/v1/evidence-versions/ver-1/review': { body: { approval_status: 'pending' } },
      }),
    )
    renderApp('/evidence/EV-0001')
    await user.click(await screen.findByRole('button', { name: '검토 요청(제출)' }))
    const post = calls.find((c) => c.method === 'POST')!
    expect(post.path).toBe('/api/v1/evidence-versions/ver-1/review')
    expect(JSON.parse(String(post.init.body))).toEqual({ action: 'submit' })
  })

  it('pending이면 승인·반려를 보이고, 반려는 사유가 없으면 호출하지 않는다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi(
      detailHandlers('admin', 'pending', {
        'POST /api/v1/evidence-versions/ver-1/review': { body: { approval_status: 'rejected' } },
      }),
    )
    renderApp('/evidence/EV-0001')
    await user.click(await screen.findByRole('button', { name: '반려' }))
    expect(screen.getByRole('alert')).toHaveTextContent('반려 사유를 입력해 주세요.')
    expect(calls.some((c) => c.method === 'POST')).toBe(false)
    await user.type(screen.getByLabelText('검토 의견(반려 시 필수)'), '보완 바람')
    await user.click(screen.getByRole('button', { name: '반려' }))
    const post = calls.find((c) => c.method === 'POST')!
    expect(JSON.parse(String(post.init.body))).toEqual({ action: 'reject', comment: '보완 바람' })
  })

  it.each([
    [409, 'self_approval_forbidden', '작성자 본인은 승인할 수 없습니다'],
    [409, 'invalid_transition', '현재 상태에서는 이 작업을 할 수 없습니다'],
    [409, 'not_current_version', '최신 버전만 검토할 수 있습니다'],
    [409, 'approved_immutable', '승인된 버전은 바꿀 수 없습니다'],
  ])('승인 시 %i %s를 안내한다', async (status, code, text) => {
    const user = userEvent.setup()
    mockApi(
      detailHandlers('editor', 'pending', {
        'POST /api/v1/evidence-versions/ver-1/review': { status, body: { code, message: '서버 메시지', request_id: 'r-rv' } },
      }),
    )
    renderApp('/evidence/EV-0001')
    await user.click(await screen.findByRole('button', { name: '승인' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(text)
    expect(alert).toHaveTextContent('r-rv')
  })

  it('새 버전 추가는 file만 보내고, 승인된 증적은 새 버전으로만 바뀐다는 안내를 보인다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi(
      detailHandlers('editor', 'approved', { 'POST /api/v1/evidence/EV-0001/versions': { status: 201, body: detail('draft') } }),
    )
    renderApp('/evidence/EV-0001')
    expect(await screen.findByText(/승인된 증적은 내용을 바꿀 수 없고 새 버전으로만 바뀝니다/)).toBeInTheDocument()
    await user.upload(screen.getByLabelText('새 버전 파일'), new File(['v2'], 'b.txt'))
    await user.click(screen.getByRole('button', { name: '새 버전 올리기' }))
    const post = calls.find((c) => c.method === 'POST')!
    const form = post.init.body as FormData
    expect([...form.keys()]).toEqual(['file'])
  })

  it('요구사항 연결은 {target, control_codes} 본문으로 보낸다(여러 개)', async () => {
    const user = userEvent.setup()
    const controls = ['CR 1.7', 'CR 1.5', 'CR 1.11'].map((c) => ({ control_code: c, title_ko: `${c} 제목`, target_control_id: `tc-${c}` }))
    const { calls } = mockApi(
      detailHandlers('editor', 'draft', {
        'GET /api/v1/targets/T-X/controls': { body: { target_id: 't1', target_code: 'T-X', total: 3, items: controls } },
        'POST /api/v1/evidence/EV-0001/links': { status: 201, body: NO_LINKS },
      }),
    )
    renderApp('/evidence/EV-0001')
    await screen.findByRole('option', { name: /T-X/ })
    await user.selectOptions(screen.getByLabelText('목표'), 'T-X')
    for (const c of ['CR 1.7', 'CR 1.5', 'CR 1.11']) {
      await user.click(await screen.findByRole('checkbox', { name: `${c} ${c} 제목` }))
    }
    await user.click(screen.getByRole('button', { name: '선택한 3개 연결' }))
    const post = calls.find((c) => c.method === 'POST')!
    expect(post.path).toBe('/api/v1/evidence/EV-0001/links')
    expect(JSON.parse(String(post.init.body))).toEqual({ target: 'T-X', control_codes: ['CR 1.7', 'CR 1.5', 'CR 1.11'] })
  })

  it('연결 해제는 쿼리 target_control_id로 DELETE한다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi(
      detailHandlers('editor', 'draft', {
        'GET /api/v1/evidence/EV-0001/links': { body: { ...NO_LINKS, links: [link('CR 1.7')] } },
        'DELETE /api/v1/evidence/EV-0001/links': { body: NO_LINKS },
      }),
    )
    renderApp('/evidence/EV-0001')
    await user.click(await screen.findByRole('button', { name: 'T-X CR 1.7 연결 해제' }))
    const del = calls.find((c) => c.method === 'DELETE')!
    expect(del.path).toBe('/api/v1/evidence/EV-0001/links?target_control_id=tc-CR%201.7')
  })
})

describe('요구사항 상세의 연결 증적 영역', () => {
  it('연결 증적 목록과 서버가 준 승인 증적 수를 보인다', async () => {
    seedSession({ orgRole: 'editor' })
    const tcBody = {
      target_control_id: 'tc-9', target_id: 't1', target_code: 'T-X', control_code: 'CR 1.1', group_code: 'FR1', title_ko: '식별 요구', status: 'in_progress',
      applicable: true, exclusion_state: null, exclusion_reason: null, owner_member_id: null, due_date: null, level_target: 2, level_achieved: 1,
      linked_evidence_count: 2, approved_evidence_count: 1,
    }
    mockApi({
      'GET /api/v1/me': { body: memberMe('editor') },
      'GET /api/v1/members': { body: MEMBERS },
      'GET /api/v1/targets/T-X': { body: { target_id: 't1', target_code: 'T-X', standard: 'IEC62443-4-2', product_code: null } },
      'GET /api/v1/targets/T-X/controls': { body: { target_id: 't1', target_code: 'T-X', total: 1, items: [tcBody] } },
      'GET /api/v1/controls/CR%201.1': { body: { control_code: 'CR 1.1', catalog: 'c', catalog_version: 'v', group_code: 'FR1', group_name_ko: '식별', title_en: 'x', title_ko: '식별 요구', level_type: 'SL', component_scope: 'all', summary_ko: null, evidence_guide_ko: null, related_controls: [], company_status: [] } },
      'GET /api/v1/target-controls/tc-9': { body: tcBody },
      'GET /api/v1/target-controls/tc-9/evidence': { body: { target_control_id: 'tc-9', links: [link('CR 1.1')] } },
      'GET /api/v1/tasks': { body: { items: [] } },
    })
    renderApp('/targets/T-X/controls/CR%201.1')
    expect(await screen.findByText('연결 증적 2건 · 승인된 증적 1건')).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'EV-0001' })).toHaveAttribute('href', '/evidence/EV-0001')
  })
})

describe('메뉴와 접근', () => {
  it('감사 로그 메뉴는 admin에게만 보이고 승인 이력은 viewer에게도 보인다', async () => {
    mockApi({ ...base('editor'), 'GET /api/v1/evidence': { body: { items: [], limit: 200, offset: 0 } } })
    const { unmount } = renderApp('/evidence')
    await screen.findByRole('heading', { name: '증적' })
    expect(screen.getByRole('link', { name: '승인 이력' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '감사 로그' })).not.toBeInTheDocument()
    unmount()
    resetApiState()
    mockApi({ ...base('admin'), 'GET /api/v1/evidence': { body: { items: [], limit: 200, offset: 0 } } })
    renderApp('/evidence')
    expect(await screen.findByRole('link', { name: '감사 로그' })).toBeInTheDocument()
  })
})
