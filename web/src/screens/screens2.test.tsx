import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App, { AppProviders } from '../App'
import type { TargetControl } from '../api/types'
import { useScreenView } from '../lib/screenContext'
import { memberMe, mockApi, renderApp, resetApiState, seedSession } from '../test-utils'

beforeEach(() => resetApiState())
afterEach(() => vi.unstubAllGlobals())

const MEMBERS = { items: [{ member_id: '00000000-0000-0000-0000-0000000000a1', display_name: '가상 담당자', org_role: 'editor', status: 'active' }] }

function base(role: 'admin' | 'editor' | 'viewer') {
  seedSession({ orgRole: role })
  return {
    'GET /api/v1/me': { body: memberMe(role) },
    'GET /api/v1/members': { body: MEMBERS },
  }
}

const tc = (over: Partial<TargetControl> = {}): TargetControl => ({
  target_control_id: 'tc-9', target_id: 't1', target_code: 'T-X', control_code: 'CR 1.1', group_code: 'FR1', title_ko: '식별 요구',
  status: 'in_progress', applicable: true, exclusion_state: null, exclusion_reason: null, owner_member_id: null, due_date: null,
  level_target: 2, level_achieved: 1, linked_evidence_count: 0, approved_evidence_count: 0, ...over,
})

const target = (over = {}) => ({
  target_id: 't1', target_code: 'T-X', name: '시험 목표', product_id: 'p1', product_code: 'P-1', product_name: '제품', profile_id: 'pr1',
  standard: 'IEC62443-4-2', standard_label: '4-2', scheme: 'ISASecure_CSA', target_level: 2, status: 'preparing',
  cert_body: null, cert_no: null, valid_until: null, total: 2, done: 1, progress_pct: 50, gap_count: 1, ...over,
})

const control = {
  control_code: 'CR 1.1', catalog: 'IEC62443-4-2', catalog_version: 'v', group_code: 'FR1', group_name_ko: '식별', title_en: 'x', title_ko: '식별 요구',
  level_type: 'SL', component_scope: 'all', summary_ko: '자체 요약입니다', evidence_guide_ko: '증적 가이드입니다', related_controls: [], company_status: [],
}

function controlHandlers(role: 'admin' | 'editor' | 'viewer', extra: Record<string, never> | object = {}) {
  return {
    ...base(role),
    'GET /api/v1/targets/T-X': { body: target() },
    'GET /api/v1/targets/T-X/controls': { body: { target_id: 't1', target_code: 'T-X', total: 1, items: [tc()] } },
    // company_status가 비어 있어도(카탈로그 새 버전 등) 목표 안 화면은 동작해야 한다
    'GET /api/v1/controls/CR%201.1': { body: control },
    'GET /api/v1/target-controls/tc-9': { body: tc() },
    'GET /api/v1/tasks': { body: { items: [] } },
    'GET /api/v1/target-controls/tc-9/evidence': { body: { target_control_id: 'tc-9', links: [] } },
    ...extra,
  }
}

describe('요구사항 상세(목표 안)', () => {
  it('목표의 요구사항 목록에서 target_control_id를 찾고, 카탈로그는 목표의 표준으로 부른다', async () => {
    const { calls } = mockApi(controlHandlers('editor'))
    renderApp('/targets/T-X/controls/CR%201.1')
    expect(await screen.findByText('자체 요약입니다')).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: '제외 요청' })).toBeInTheDocument()
    const ctl = calls.find((c) => c.path.startsWith('/api/v1/controls/'))!
    expect(ctl.path).toBe('/api/v1/controls/CR%201.1?catalog=IEC62443-4-2')
    expect(calls.some((c) => c.path === '/api/v1/target-controls/tc-9')).toBe(true)
  })

  it('목표에 없는 요구사항이면 안내한다', async () => {
    mockApi(controlHandlers('editor', { 'GET /api/v1/targets/T-X/controls': { body: { target_id: 't1', target_code: 'T-X', total: 0, items: [] } } }))
    renderApp('/targets/T-X/controls/CR%201.1')
    expect(await screen.findByText('이 목표에 포함되지 않은 요구사항입니다.')).toBeInTheDocument()
  })

  it('저장하면 바뀐 필드만 PATCH로 보낸다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi(controlHandlers('editor', { 'PATCH /api/v1/target-controls/tc-9': { body: tc({ status: 'done' }) } }))
    renderApp('/targets/T-X/controls/CR%201.1')
    await user.selectOptions(await screen.findByLabelText('상태'), 'done')
    await user.click(screen.getByRole('button', { name: '저장' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true))
    const patch = calls.find((c) => c.method === 'PATCH')!
    expect(JSON.parse(String(patch.init.body))).toEqual({ status: 'done' })
  })

  it('작업을 추가하면 목표·요구사항 ID와 제목을 보낸다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi(controlHandlers('editor', { 'POST /api/v1/tasks': { status: 201, body: {} } }))
    renderApp('/targets/T-X/controls/CR%201.1')
    await user.type(await screen.findByLabelText('작업 제목'), '문서 보강')
    await user.click(screen.getByRole('button', { name: '작업 추가' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
    expect(JSON.parse(String(calls.find((c) => c.method === 'POST')!.init.body))).toEqual({
      target: 'T-X', target_control_id: 'tc-9', title: '문서 보강', due_date: null,
    })
  })

  it('viewer는 읽기만 한다(저장·작업·제외 버튼 없음)', async () => {
    mockApi(controlHandlers('viewer'))
    renderApp('/targets/T-X/controls/CR%201.1')
    await screen.findByText('자체 요약입니다')
    await screen.findByText('진행 중', { selector: 'dd' })
    expect(screen.queryByRole('button', { name: '저장' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '작업 추가' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '제외 요청' })).not.toBeInTheDocument()
  })

  it('작업 완료 처리가 403이면 오류를 보여 준다', async () => {
    const user = userEvent.setup()
    const task = { task_id: 'k1', target_id: 't1', target_code: 'T-X', target_control_id: 'tc-9', control_code: 'CR 1.1', title: '작업', assignee_member_id: null, start_date: null, due_date: null, milestone: false, done_at: null }
    mockApi(controlHandlers('editor', {
      'GET /api/v1/tasks': { body: { items: [task] } },
      'PATCH /api/v1/tasks/k1': { status: 403, body: { code: 'forbidden', message: '권한이 없습니다', request_id: 'r' } },
    }))
    renderApp('/targets/T-X/controls/CR%201.1')
    await user.click(await screen.findByRole('button', { name: '완료 처리' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('권한이 없습니다')
  })
})

function Probe() {
  return <output aria-label="view">{JSON.stringify(useScreenView())}</output>
}

const progress = (kind: 'SL' | 'ML') => ({
  target_id: 't1', target_code: 'T-X', name: 'n', standard: kind === 'SL' ? 'IEC62443-4-2' : 'IEC62443-4-1', scheme: 's', target_level: 2,
  total: 2, done: 1, progress_pct: 50, gap_count: 1,
  groups: [
    { group_code: 'G1', group_name: '그룹 하나', total: 2, done: 1, excluded: 0, progress_pct: 50, level_target: 2, level_achieved: 1 },
    { group_code: 'G2', group_name: '그룹 둘', total: 1, done: 1, excluded: 0, progress_pct: null, level_target: null, level_achieved: null },
  ],
  matrix: { kind, rows: [
    { group_code: 'G1', group_name: '그룹 하나', level_target: 2, level_achieved: 1 },
    { group_code: 'G2', group_name: '그룹 둘', level_target: null, level_achieved: null },
  ] },
})

describe('목표 상세', () => {
  function handlers(kind: 'SL' | 'ML') {
    return {
      ...base('viewer'),
      'GET /api/v1/targets/T-X': { body: target() },
      'GET /api/v1/targets/T-X/progress': { body: progress(kind) },
      'GET /api/v1/targets/T-X/controls': { body: { target_id: 't1', target_code: 'T-X', total: 5, items: [tc()] } },
    }
  }

  it('4-2(SL)는 FR 머리글과 SL 매트릭스를 보여 주고 값이 없으면 "-"로 표시한다', async () => {
    mockApi(handlers('SL'))
    renderApp('/targets/T-X')
    const matrixHeading = await screen.findByRole('heading', { name: 'SL(보안 수준) 갭 매트릭스' })
    expect(screen.getByRole('heading', { name: 'FR별 진척' })).toBeInTheDocument()
    expect(screen.getAllByRole('columnheader', { name: 'FR(기본 요구사항)' }).length).toBeGreaterThan(0)
    const table = matrixHeading.nextElementSibling as HTMLElement
    const rows = within(table).getAllByRole('row')
    expect(within(rows[1]).getAllByRole('cell').map((c) => c.textContent)).toEqual(['2', '1', '부족'])
    expect(within(rows[2]).getAllByRole('cell').map((c) => c.textContent)).toEqual(['-', '-', '-'])
  })

  it('4-1(ML)은 실천영역 머리글과 ML 매트릭스로 바뀐다', async () => {
    mockApi(handlers('ML'))
    renderApp('/targets/T-X')
    expect(await screen.findByRole('heading', { name: 'ML(성숙도 수준) 갭 매트릭스' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '실천영역별 진척' })).toBeInTheDocument()
    expect(screen.getAllByRole('columnheader', { name: '실천영역(Practice)' }).length).toBeGreaterThan(0)
  })

  it('"갭만 보기"는 gap=true 쿼리를 보내고, 일부만 표시하면 안내한다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi(handlers('SL'))
    renderApp('/targets/T-X')
    expect(await screen.findByText('5건 중 1건 표시')).toBeInTheDocument()
    await user.click(screen.getByRole('checkbox', { name: '갭만 보기' }))
    await waitFor(() => expect(calls.some((c) => c.path.includes('gap=true'))).toBe(true))
  })

  it('화면 문맥에 목표의 제품 코드가 붙는다', async () => {
    mockApi(handlers('SL'))
    render(
      <MemoryRouter initialEntries={['/targets/T-X']}>
        <AppProviders>
          <App />
          <Probe />
        </AppProviders>
      </MemoryRouter>,
    )
    await waitFor(() =>
      expect(JSON.parse(screen.getByLabelText('view').textContent ?? '')).toEqual({ page: 'target_detail', target_code: 'T-X', product_code: 'P-1' }),
    )
  })

  it('목표 안 요구사항 화면의 문맥에도 제품 코드가 붙는다', async () => {
    mockApi(controlHandlers('viewer'))
    render(
      <MemoryRouter initialEntries={['/targets/T-X/controls/CR%201.1']}>
        <AppProviders>
          <App />
          <Probe />
        </AppProviders>
      </MemoryRouter>,
    )
    await waitFor(() =>
      expect(JSON.parse(screen.getByLabelText('view').textContent ?? '')).toEqual({
        page: 'control_detail', target_code: 'T-X', control_code: 'CR 1.1', product_code: 'P-1',
      }),
    )
  })
})

describe('인증 목표 만들기', () => {
  it('선택한 값으로 POST /targets 본문을 만든다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi({
      ...base('admin'),
      'GET /api/v1/products': { body: { items: [{ product_id: 'p1', product_code: 'P-1', name: '제품', type: 'digital_product', component_type: null, cra_class: null, notes: null }] } },
      'GET /api/v1/profiles': { body: { items: [
        { id: 'pr1', name: '기준선', kind: 'cert_baseline', standard: 'IEC62443-4-2', target_level: 2, version: 'v1', published_at: '2026-11-28', control_count: 10 },
        { id: 'pr2', name: '미게시', kind: 'cert_baseline', standard: 'IEC62443-4-2', target_level: 2, version: 'v2', published_at: null, control_count: 10 },
      ] } },
      'GET /api/v1/targets': { body: { items: [target({ target_id: 't41', target_code: 'T-41', standard: 'IEC62443-4-1', standard_label: '4-1', scheme: 'ISASecure_SDLA', product_code: null })] } },
      'GET /api/v1/scheme-rules': { body: { version: 'v', checked_on: '2026-12-03', sources: [], rules: {
        IECEE_CB: { standards: null, min_level: 1, scope_exclusion: true, prerequisite_scheme: null, note: 'CB 규칙' },
        ISASecure_CSA: { standards: ['IEC62443-4-2'], min_level: 1, scope_exclusion: false, prerequisite_scheme: 'ISASecure_SDLA', note: 'CSA 규칙' },
      } } },
      'POST /api/v1/targets': { status: 201, body: target() },
      'GET /api/v1/targets/T-NEW': { body: target() },
    })
    renderApp('/targets/new')
    await user.type(await screen.findByLabelText('목표 코드'), 'T-NEW')
    await screen.findByRole('option', { name: /P-1/ })
    await user.selectOptions(screen.getByLabelText(/^제품/), 'P-1')
    await user.selectOptions(screen.getByLabelText('기준선'), 'pr1')
    expect(screen.queryByRole('option', { name: /미게시/ })).not.toBeInTheDocument()
    // 기본 방식은 IECEE CB, 규칙 안내는 서버 /scheme-rules에서 온다
    expect(await screen.findByText(/CB 규칙/)).toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('인증 방식'), 'ISASecure_CSA')
    expect(await screen.findByText(/선행 목표에 필요한 인증 방식: ISASecure SDLA/)).toBeInTheDocument()
    await screen.findByRole('option', { name: /T-41/ })
    await user.selectOptions(screen.getByLabelText(/^선행 4-1 목표/), 'T-41')
    await user.click(screen.getByRole('button', { name: '목표 만들기' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
    expect(JSON.parse(String(calls.find((c) => c.method === 'POST')!.init.body))).toEqual({
      code: 'T-NEW', name: null, product: 'P-1', profile_id: 'pr1', scheme: 'ISASecure_CSA', target_level: null, cert_body: null,
      prerequisite: 'T-41',
    })
  })

  it('TÜV SÜD 자체 인증을 고르면 선행 4-1 필수와 안내 값을 보여 준다(ADR-017)', async () => {
    const user = userEvent.setup()
    mockApi({
      ...base('admin'),
      'GET /api/v1/products': { body: { items: [] } },
      'GET /api/v1/profiles': { body: { items: [] } },
      'GET /api/v1/targets': { body: { items: [] } },
      'GET /api/v1/scheme-rules': { body: { version: 'v', checked_on: '2026-12-11', sources: [], rules: {
        IECEE_CB: { standards: null, min_level: 1, scope_exclusion: true, prerequisite_scheme: null, note: 'CB 규칙' },
        ISASecure_CSA: { standards: ['IEC62443-4-2'], min_level: 1, scope_exclusion: false, prerequisite_scheme: 'ISASecure_SDLA', prerequisite_required: true, note: 'CSA 규칙' },
        TUVSUD_mark: { standards: ['IEC62443-4-1', 'IEC62443-4-2', 'IEC62443-3-3'], min_level: 1, scope_exclusion: false, prerequisite_scheme: null, prerequisite_required: true, process_min_level: 2, validity_years_max: 3, surveillance_months: 12, note: 'TÜV SÜD 규칙' },
      } } },
    })
    renderApp('/targets/new')
    expect(await screen.findByText(/CB 규칙/)).toBeInTheDocument()
    expect(screen.queryByText(/선행 4-1 목표가 필요합니다/)).not.toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('인증 방식'), 'TUVSUD_mark')
    const note = await screen.findByText(/선행 4-1 목표가 필요합니다\(인증 방식 무관\)/)
    expect(note).toHaveTextContent('4-1 목표의 최소 성숙도: 2.')
    expect(note).toHaveTextContent('인증서는 최대 약 3년, 사후 심사는 12개월마다입니다.')
    expect(screen.getByText(/범위 축소 제외 불가/)).toBeInTheDocument()
    // 선행 스킴을 지정하는 규칙(CSA)은 기존 안내만 보이고 이 문단은 나오지 않는다
    await user.selectOptions(screen.getByLabelText('인증 방식'), 'ISASecure_CSA')
    expect(await screen.findByText(/선행 목표에 필요한 인증 방식: ISASecure SDLA/)).toBeInTheDocument()
    expect(screen.queryByText(/선행 4-1 목표가 필요합니다/)).not.toBeInTheDocument()
  })
})

describe('운영자 화면', () => {
  const opSession = () => {
    seedSession({ kind: 'platform', platformRoles: ['operator'] })
    return { 'GET /api/v1/me': { body: { kind: 'platform', email: 'op@example.invalid', platform_roles: ['operator'] } } }
  }

  it('카탈로그 CSV 적재는 source·version·file을 multipart로 보낸다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi({
      ...opSession(),
      'GET /api/v1/profiles': { body: { items: [] } },
      'POST /api/v1/catalog/import': { body: { catalog: 'src', version: 'v9', total: 3, created: 2, updated: 1 } },
    })
    renderApp('/operator')
    await user.type(await screen.findByLabelText('카탈로그 출처(source)'), 'src')
    await user.type(screen.getAllByLabelText('버전')[0], 'v9')
    await user.upload(screen.getByLabelText('CSV 파일'), new File(['code\n'], 'c.csv', { type: 'text/csv' }))
    await user.click(screen.getByRole('button', { name: '적재' }))
    expect(await screen.findByText('src v9: 전체 3행, 신규 2건, 갱신 1건')).toBeInTheDocument()
    const form = calls.find((c) => c.method === 'POST')!.init.body as FormData
    expect([form.get('source'), form.get('version'), (form.get('file') as File).name]).toEqual(['src', 'v9', 'c.csv'])
  })

  it('기준선 게시는 JSON 본문을 보낸다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi({
      ...opSession(),
      'GET /api/v1/profiles': { body: { items: [] } },
      'POST /api/v1/profiles': { status: 201, body: { id: 'n', name: '새 기준선', kind: 'cert_baseline', standard: 'S', target_level: null, version: 'v2', published_at: '2026-12-10', control_count: 2 } },
    })
    renderApp('/operator')
    await user.type(await screen.findByLabelText('이름'), '새 기준선')
    await user.type(screen.getAllByLabelText('버전')[1], 'v2')
    await user.type(screen.getByLabelText('표준(카탈로그 source)'), 'S')
    await user.type(screen.getByLabelText(/추가할 요구사항 코드/), 'A-1, A-2')
    await user.click(screen.getByRole('button', { name: '게시' }))
    expect(await screen.findByText(/새 기준선 v2을\(를\) 게시했습니다/)).toBeInTheDocument()
    expect(JSON.parse(String(calls.find((c) => c.method === 'POST')!.init.body))).toEqual({
      name: '새 기준선', kind: 'cert_baseline', standard: 'S', target_level: null, version: 'v2', source_profile_id: null,
      items: [{ control_code: 'A-1' }, { control_code: 'A-2' }], publish: true,
    })
  })
})

describe('developer 화면', () => {
  it('회수는 DELETE /platform/roles?email=&role=operator로 보낸다', async () => {
    const user = userEvent.setup()
    seedSession({ kind: 'platform', platformRoles: ['developer'] })
    const { calls } = mockApi({
      'GET /api/v1/me': { body: { kind: 'platform', email: 'dev@example.invalid', platform_roles: ['developer'] } },
      'DELETE /api/v1/platform/roles': { body: { email: 'op@example.invalid', role: 'operator', revoked: 1 } },
      'POST /api/v1/platform/roles': { status: 201, body: { id: 'i', email: 'op@example.invalid', role: 'operator' } },
    })
    renderApp('/developer')
    await user.type(await screen.findByLabelText('대상 이메일'), 'op@example.invalid')
    await user.click(screen.getByRole('button', { name: 'operator 회수' }))
    expect(await screen.findByText('operator 역할을 회수했습니다(1건)')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'DELETE')!.path).toBe('/api/v1/platform/roles?email=op%40example.invalid&role=operator')
    await user.click(screen.getByRole('button', { name: 'operator 부여' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
    expect(JSON.parse(String(calls.find((c) => c.method === 'POST')!.init.body))).toEqual({ email: 'op@example.invalid', role: 'operator' })
  })
})

describe('초대 수락', () => {
  it('토큰과 표시 이름을 보내고 로그인 상태로 대시보드에 간다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi({
      'POST /api/v1/invitations/accept': { body: { access_token: 'tok', token_type: 'bearer', expires_in: 60, org_role: 'editor', member_id: 'm', organization_id: 'o' } },
      'GET /api/v1/me': { body: memberMe('editor') },
      'GET /api/v1/members': { body: { items: [] } },
      'GET /api/v1/dashboard': { body: { today: '2026-12-10', deadline_window_days: 14, targets: [], due_soon: [], pending_approval_count: 0, pending_exclusion_count: 0 } },
    })
    renderApp('/invite?token=abc.def')
    await user.type(await screen.findByLabelText('표시 이름(선택)'), '신규 구성원')
    await user.click(screen.getByRole('button', { name: '초대 수락' }))
    expect(await screen.findByRole('heading', { name: '대시보드' })).toBeInTheDocument()
    expect(JSON.parse(String(calls.find((c) => c.method === 'POST')!.init.body))).toEqual({ token: 'abc.def', display_name: '신규 구성원' })
    expect(sessionStorage.getItem('ct.session')).not.toContain('abc.def')
  })

  it.each([
    [401, 'unauthorized', '초대 링크가 만료되었거나 올바르지 않습니다'],
    [409, 'conflict', '이미 수락했거나 취소된 초대입니다'],
  ])('오류 %i는 메시지로 보여 준다', async (status, code, message) => {
    const user = userEvent.setup()
    mockApi({ 'POST /api/v1/invitations/accept': { status, body: { code, message, request_id: 'r' } } })
    renderApp('/invite?token=t')
    await user.click(await screen.findByRole('button', { name: '초대 수락' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
  })

  it('토큰이 없으면 안내한다', () => {
    mockApi({})
    renderApp('/invite')
    expect(screen.getByRole('alert')).toHaveTextContent('초대 링크가 올바르지 않습니다')
  })
})

describe('로그인·세션 보강', () => {
  it('409인데 후보 회사 ID를 읽을 수 없으면 서버 메시지를 오류로 보여 준다', async () => {
    const user = userEvent.setup()
    mockApi({ 'POST /api/v1/auth/dev-login': { status: 409, body: { code: 'organization_selection_required', message: '회사를 선택하세요', request_id: 'r' } } })
    renderApp('/login')
    await user.type(await screen.findByLabelText('이메일'), 'user@example.invalid')
    await user.click(screen.getByRole('button', { name: '로그인' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('회사를 선택하세요')
    expect(screen.queryByRole('radio')).not.toBeInTheDocument()
  })

  it('권한 표시는 /me의 현재 역할을 우선한다(로그인 때는 viewer, 지금은 admin)', async () => {
    seedSession({ orgRole: 'viewer' })
    mockApi({
      ...base('admin'),
      'GET /api/v1/products': { body: { items: [] } },
    })
    renderApp('/products')
    expect(await screen.findByRole('button', { name: '등록' })).toBeInTheDocument()
  })
})

describe('제품 상세: CRA 제품 분류 (ADR-016)', () => {
  const product = {
    product_id: 'p1', product_code: 'P-1', name: '시험 스위치', type: 'digital_product', component_type: 'NDR',
    cra_class: null, cra_class_basis: null, cra_class_decided_by: null, cra_class_decided_at: null, notes: null,
  }

  it('admin은 분류를 고르고 근거 없이 저장하면 막히고, 근거를 적으면 PUT으로 보낸다', async () => {
    const user = userEvent.setup()
    const saved = { ...product, cra_class: 'important_1', cra_class_basis: '부속서 III 1등급', cra_class_decided_by: '00000000-0000-0000-0000-0000000000a1', cra_class_decided_at: '2026-12-03T00:00:00Z' }
    const { calls } = mockApi({
      ...base('admin'),
      'GET /api/v1/products/P-1': { body: product },
      'GET /api/v1/targets': { body: { items: [] } },
      'PUT /api/v1/products/P-1/cra-class': { body: saved },
    })
    renderApp('/products/P-1')
    expect(await screen.findByText('미판정', { selector: 'dd' })).toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('CRA 제품 분류'), 'important_1')
    await user.click(screen.getByRole('button', { name: '분류 저장' }))
    expect(screen.getByRole('alert')).toHaveTextContent('판정 근거를 입력하세요')
    await user.type(screen.getByLabelText('판정 근거(분류를 정하면 필수)'), '부속서 III 1등급')
    await user.click(screen.getByRole('button', { name: '분류 저장' }))
    await waitFor(() => expect(calls.some((c) => c.init.method === 'PUT')).toBe(true))
    const put = calls.find((c) => c.init.method === 'PUT')!
    expect(JSON.parse(String(put.init.body))).toEqual({ cra_class: 'important_1', basis: '부속서 III 1등급' })
  })

  it('viewer에게는 판정 양식이 없다', async () => {
    mockApi({
      ...base('viewer'),
      'GET /api/v1/products/P-1': { body: { ...product, cra_class: 'important_1', cra_class_basis: '근거' } },
      'GET /api/v1/targets': { body: { items: [] } },
    })
    renderApp('/products/P-1')
    expect(await screen.findByText('중요 제품 1등급', { exact: false })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '분류 저장' })).not.toBeInTheDocument()
  })
})

describe('목표 상세: 선행 목표·규칙 불일치 (ADR-016)', () => {
  const progress = {
    target_id: 't1', target_code: 'T-X', name: '시험 목표', standard: 'IEC62443-4-2', scheme: 'ISASecure_CSA', target_level: 2,
    total: 2, done: 1, progress_pct: 50, gap_count: 1, groups: [], matrix: { kind: 'SL', rows: [] },
  }
  const handlers = (over = {}) => ({
    ...base('viewer'),
    'GET /api/v1/targets/T-X': { body: target(over) },
    'GET /api/v1/targets/T-X/progress': { body: progress },
    'GET /api/v1/targets/T-X/controls': { body: { target_id: 't1', target_code: 'T-X', total: 0, items: [] } },
  })

  it('rule_issues가 있으면 규칙 불일치 안내와 사유 목록을 보인다', async () => {
    mockApi(handlers({ rule_issues: [{ code: 'prerequisite_scheme', message: '선행 목표의 인증 방식이 ISASecure SDLA가 아닙니다' }] }))
    renderApp('/targets/T-X')
    const note = await screen.findByRole('note')
    expect(note).toHaveClass('notice-warn')
    expect(note).toHaveTextContent('규칙 불일치')
    expect(within(note).getByText('선행 목표의 인증 방식이 ISASecure SDLA가 아닙니다')).toBeInTheDocument()
  })

  it('rule_issues가 없거나 비어 있으면 안내가 없다', async () => {
    mockApi(handlers({ rule_issues: [] }))
    renderApp('/targets/T-X')
    await screen.findByText('선행 4-1 목표')
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
    expect(screen.queryByText(/규칙 불일치/)).not.toBeInTheDocument()
  })

  it('선행 목표가 있으면 그 목표로 가는 링크를, 없으면 -를 보인다', async () => {
    mockApi(handlers({ prerequisite_target_id: 't41', prerequisite_target_code: 'T-41' }))
    renderApp('/targets/T-X')
    expect(await screen.findByRole('link', { name: 'T-41' })).toHaveAttribute('href', '/targets/T-41')
  })

  it('선행 목표가 없으면 링크가 없다', async () => {
    mockApi(handlers({ prerequisite_target_id: null, prerequisite_target_code: null }))
    renderApp('/targets/T-X')
    expect((await screen.findByText('선행 4-1 목표')).nextElementSibling).toHaveTextContent('-')
    expect(screen.queryByRole('link', { name: /^T-41$/ })).not.toBeInTheDocument()
  })
})

describe('인증 목표 만들기: 보조 조회 실패', () => {
  it('규칙·목표 조회가 실패해도 양식은 쓸 수 있고 오류를 알린다', async () => {
    const user = userEvent.setup()
    const err = { status: 500, body: { code: 'internal', message: '서버 오류', request_id: 'r-1' } }
    const { calls } = mockApi({
      ...base('admin'),
      'GET /api/v1/products': { body: { items: [] } },
      'GET /api/v1/profiles': { body: { items: [] } },
      'GET /api/v1/targets': err,
      'GET /api/v1/scheme-rules': err,
      'POST /api/v1/targets': { status: 201, body: target() },
      'GET /api/v1/targets/T-NEW': { body: target() },
    })
    renderApp('/targets/new')
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.queryByText(/인증 방식 규칙:/)).not.toBeInTheDocument()
    await user.type(screen.getByLabelText(/^목표 코드/), 'T-NEW')
    expect(screen.getByRole('button', { name: '목표 만들기' })).toBeEnabled()
    await user.selectOptions(screen.getByLabelText('인증 방식'), 'ISASecure_CSA')
    expect(calls.some((c) => c.path.includes('scheme-rules'))).toBe(true)
  })
})
