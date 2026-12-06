import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { TargetControl } from '../api/types'
import ExclusionPanel from '../components/ExclusionPanel'
import { memberMe, mockApi, renderApp, resetApiState, seedSession } from '../test-utils'

beforeEach(() => resetApiState())
afterEach(() => vi.unstubAllGlobals())

const ORG_A = '00000000-0000-0000-0000-00000000a001'
const ORG_B = '00000000-0000-0000-0000-00000000b002'

describe('로그인 흐름', () => {
  it('이메일로 로그인하면 세션을 저장하고 대시보드로 간다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi({
      'POST /api/v1/auth/dev-login': {
        body: { access_token: 'tok', token_type: 'bearer', expires_in: 60, org_role: 'viewer', member_id: 'm', organization_id: ORG_A },
      },
      'GET /api/v1/me': { body: memberMe('viewer') },
      'GET /api/v1/members': { body: { items: [] } },
      'GET /api/v1/dashboard': { body: { today: '2026-12-10', deadline_window_days: 14, targets: [], due_soon: [], pending_approval_count: 0, pending_exclusion_count: 0 } },
    })
    renderApp('/login')
    await user.type(await screen.findByLabelText('이메일'), 'user@example.invalid')
    await user.click(screen.getByRole('button', { name: '로그인' }))
    expect(await screen.findByRole('heading', { name: '대시보드' })).toBeInTheDocument()
    expect(JSON.parse(String(calls.find((c) => c.method === 'POST')!.init.body))).toEqual({ email: 'user@example.invalid' })
    expect(sessionStorage.getItem('ct.session')).not.toContain('example.invalid')
  })

  it('여러 회사면 409를 받아 회사를 고르게 하고 organization_id로 다시 요청한다', async () => {
    const user = userEvent.setup()
    let n = 0
    const { calls } = mockApi({
      'POST /api/v1/auth/dev-login': () => {
        n += 1
        return n === 1
          ? { status: 409, body: { code: 'organization_selection_required', message: `여러 회사에 속해 있습니다. organization_id로 선택하세요: ${ORG_A}, ${ORG_B}`, request_id: 'r1' } }
          : { body: { access_token: 'tok', token_type: 'bearer', expires_in: 60, org_role: 'editor' } }
      },
      'GET /api/v1/me': { body: memberMe('editor') },
      'GET /api/v1/members': { body: { items: [] } },
      'GET /api/v1/dashboard': { body: { today: '2026-12-10', deadline_window_days: 14, targets: [], due_soon: [], pending_approval_count: 0, pending_exclusion_count: 0 } },
    })
    renderApp('/login')
    await user.type(await screen.findByLabelText('이메일'), 'user@example.invalid')
    await user.click(screen.getByRole('button', { name: '로그인' }))
    const radios = await screen.findAllByRole('radio')
    expect(radios).toHaveLength(2)
    await user.click(radios[1])
    await user.click(screen.getByRole('button', { name: '로그인' }))
    expect(await screen.findByRole('heading', { name: '대시보드' })).toBeInTheDocument()
    expect(JSON.parse(String(calls.filter((c) => c.method === 'POST')[1].init.body))).toEqual({ email: 'user@example.invalid', organization_id: ORG_B })
  })

  it('플랫폼 계정 탭은 platform 로그인을 부르고 operator면 운영자 화면으로 간다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi({
      'POST /api/v1/auth/dev-login/platform': { body: { access_token: 'tok', token_type: 'bearer', expires_in: 60, platform_roles: ['operator'] } },
      'GET /api/v1/me': { body: { kind: 'platform', email: 'op@example.invalid', platform_roles: ['operator'] } },
      'GET /api/v1/profiles': { body: { items: [] } },
    })
    renderApp('/login')
    await user.click(await screen.findByRole('tab', { name: '플랫폼 계정' }))
    await user.type(await screen.findByLabelText('이메일'), 'op@example.invalid')
    await user.click(screen.getByRole('button', { name: '로그인' }))
    expect(await screen.findByRole('heading', { name: '운영자' })).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')!.path).toBe('/api/v1/auth/dev-login/platform')
  })

  it('로그인 실패 메시지를 role=alert로 보여 준다', async () => {
    const user = userEvent.setup()
    mockApi({ 'POST /api/v1/auth/dev-login': { status: 401, body: { code: 'unauthorized', message: '로그인할 수 없습니다', request_id: 'r' } } })
    renderApp('/login')
    await user.type(await screen.findByLabelText('이메일'), 'user@example.invalid')
    await user.click(screen.getByRole('button', { name: '로그인' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('로그인할 수 없습니다')
  })
})

const dashboard = {
  today: '2026-12-10',
  deadline_window_days: 14,
  targets: [
    { target_id: '1', target_code: 'T-SDLA', name: '개발 수명주기', product_code: null, product_name: null, standard: '4-1', scheme: 'ISASecure_SDLA', target_level: 2, status: 'preparing', total: 47, done: 18, progress_pct: 38.3, gap_count: 29, due_soon_count: 2, pending_approval_count: 0, valid_until: null },
    { target_id: '2', target_code: 'T-IS2000-SL2', name: '스위치', product_code: 'IS-2000', product_name: 'x', standard: '4-2', scheme: 'ISASecure_CSA', target_level: 2, status: 'preparing', total: 53, done: 11, progress_pct: 20.8, gap_count: 42, due_soon_count: 0, pending_approval_count: 0, valid_until: null },
  ],
  due_soon: [],
  pending_approval_count: 0,
  pending_exclusion_count: 0,
}

describe('대시보드', () => {
  it('API가 준 진척·갭 값을 그대로 보여 준다', async () => {
    seedSession({ orgRole: 'viewer' })
    mockApi({
      'GET /api/v1/me': { body: memberMe('viewer') },
      'GET /api/v1/members': { body: { items: [] } },
      'GET /api/v1/dashboard': { body: dashboard },
    })
    renderApp('/')
    const sdla = (await screen.findByRole('link', { name: 'T-SDLA' })).closest('tr')!
    expect(within(sdla).getByText('38.3%')).toBeInTheDocument()
    expect(within(sdla).getAllByRole('cell')[3]).toHaveTextContent('29')
    const is2000 = screen.getByRole('link', { name: 'T-IS2000-SL2' }).closest('tr')!
    expect(within(is2000).getByText('20.8%')).toBeInTheDocument()
    expect(within(is2000).getAllByRole('cell')[3]).toHaveTextContent('42')
  })

  it('목업 회사로 로그인하면 "목업 데이터" 배지를 보이고, 일반 회사는 숨긴다', async () => {
    seedSession({ orgRole: 'viewer' })
    mockApi({
      'GET /api/v1/me': { body: memberMe('viewer', '파일럿 회사 (목업)') },
      'GET /api/v1/members': { body: { items: [] } },
      'GET /api/v1/dashboard': { body: dashboard },
    })
    renderApp('/')
    expect(await screen.findByText('목업 데이터')).toBeInTheDocument()
  })

  it('일반 회사에는 배지가 없다', async () => {
    seedSession({ orgRole: 'viewer' })
    mockApi({
      'GET /api/v1/me': { body: memberMe('viewer') },
      'GET /api/v1/members': { body: { items: [] } },
      'GET /api/v1/dashboard': { body: dashboard },
    })
    renderApp('/')
    await screen.findByRole('link', { name: 'T-SDLA' })
    expect(screen.queryByText('목업 데이터')).not.toBeInTheDocument()
  })

  it('서버가 401을 주면 로그인 화면으로 돌아간다', async () => {
    seedSession({ orgRole: 'viewer' })
    mockApi({
      'GET /api/v1/me': { status: 401, body: { code: 'unauthorized', message: '만료', request_id: 'r' } },
      'GET /api/v1/members': { status: 401, body: { code: 'unauthorized', message: '만료', request_id: 'r' } },
      'GET /api/v1/dashboard': { status: 401, body: { code: 'unauthorized', message: '만료', request_id: 'r' } },
    })
    renderApp('/')
    expect(await screen.findByRole('heading', { name: '개발용 로그인' })).toBeInTheDocument()
    expect(sessionStorage.getItem('ct.session')).toBeNull()
  })
})

describe('역할별 쓰기 버튼', () => {
  const products = { 'GET /api/v1/products': { body: { items: [] } } }

  it('admin은 제품 등록 폼을 본다', async () => {
    seedSession({ orgRole: 'admin' })
    mockApi({ ...products, 'GET /api/v1/me': { body: memberMe('admin') }, 'GET /api/v1/members': { body: { items: [] } } })
    renderApp('/products')
    expect(await screen.findByRole('button', { name: '등록' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '인증 목표 만들기' })).toBeInTheDocument()
  })

  it('viewer·editor는 제품 등록과 목표 만들기 메뉴가 없다', async () => {
    seedSession({ orgRole: 'editor' })
    mockApi({ ...products, 'GET /api/v1/me': { body: memberMe('editor') }, 'GET /api/v1/members': { body: { items: [] } } })
    renderApp('/products')
    expect(await screen.findByText('등록된 제품이 없습니다.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '등록' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '인증 목표 만들기' })).not.toBeInTheDocument()
  })

  it('서버가 403을 주면 오류 메시지를 보여 준다', async () => {
    const user = userEvent.setup()
    seedSession({ orgRole: 'admin' })
    mockApi({
      ...products,
      'POST /api/v1/products': { status: 403, body: { code: 'forbidden', message: '권한이 없습니다', request_id: 'r-403' } },
      'GET /api/v1/me': { body: memberMe('admin') },
      'GET /api/v1/members': { body: { items: [] } },
    })
    renderApp('/products')
    await user.type(await screen.findByLabelText('제품 코드'), 'P-1')
    await user.type(screen.getByLabelText('제품 이름'), '시험 제품')
    await user.click(screen.getByRole('button', { name: '등록' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('권한이 없습니다')
  })

  it('operator가 아니면 운영자 메뉴가 없고 developer는 developer 메뉴를 본다', async () => {
    seedSession({ kind: 'platform', platformRoles: ['developer'] })
    mockApi({ 'GET /api/v1/me': { body: { kind: 'platform', email: 'dev@example.invalid', platform_roles: ['developer'] } } })
    renderApp('/developer')
    expect(await screen.findByRole('heading', { name: 'operator 역할 관리' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '운영자' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'developer' })).toBeInTheDocument()
  })
})

describe('제품 CSV 행별 오류', () => {
  it('오류 행을 표로 보여 준다', async () => {
    const user = userEvent.setup()
    seedSession({ orgRole: 'admin' })
    mockApi({
      'GET /api/v1/products': { body: { items: [] } },
      'GET /api/v1/me': { body: memberMe('admin') },
      'GET /api/v1/members': { body: { items: [] } },
      'POST /api/v1/products/import': {
        body: { batch_id: 'b', status: 'applied', total: 3, created: 2, failed: 1, replayed: false, errors: [{ row_no: 3, code: 'X-1', error: 'type이 올바르지 않습니다' }] },
      },
    })
    renderApp('/products')
    const input = await screen.findByLabelText('CSV 파일')
    await user.upload(input, new File(['code,name,type\n'], 'p.csv', { type: 'text/csv' }))
    await user.click(screen.getByRole('button', { name: '가져오기' }))
    expect(await screen.findByText(/전체 3행 중 2행 등록, 1행 오류/)).toBeInTheDocument()
    expect(screen.getByText('type이 올바르지 않습니다')).toBeInTheDocument()
  })
})

describe('제외 요청', () => {
  const tc: TargetControl = {
    target_control_id: 'tc-1', target_id: 't', target_code: 'T-A', control_code: 'SR-1', group_code: 'SR', title_ko: '제목',
    status: 'in_progress', applicable: true, exclusion_state: null, exclusion_reason: null, owner_member_id: null, due_date: null,
    level_target: 2, level_achieved: 1, linked_evidence_count: 0, approved_evidence_count: 0,
  }

  it('사유가 비어 있으면 요청을 보내지 않고 오류를 보여 준다', async () => {
    const user = userEvent.setup()
    const { fn } = mockApi({})
    render(<ExclusionPanel tc={tc} canRequest canDecide={false} onChanged={() => {}} />)
    await user.click(screen.getByRole('button', { name: '제외 요청' }))
    expect(screen.getByRole('alert')).toHaveTextContent('제외 사유를 입력하세요')
    expect(fn).not.toHaveBeenCalled()
  })

  it('사유를 적으면 exclusion 경로로 요청한다', async () => {
    const user = userEvent.setup()
    const onChanged = vi.fn()
    const { calls } = mockApi({ 'POST /api/v1/target-controls/tc-1/exclusion': { body: { ...tc, exclusion_state: 'requested' } } })
    render(<ExclusionPanel tc={tc} canRequest canDecide={false} onChanged={onChanged} />)
    await user.type(screen.getByLabelText('제외 사유(필수)'), '해당 기능이 없음')
    await user.click(screen.getByRole('button', { name: '제외 요청' }))
    await vi.waitFor(() => expect(onChanged).toHaveBeenCalled())
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ action: 'request', reason: '해당 기능이 없음', basis: 'not_applicable' })
  })

  it('제외 근거로 범위 축소를 고르면 basis=scope로 보낸다', async () => {
    const user = userEvent.setup()
    const { calls } = mockApi({ 'POST /api/v1/target-controls/tc-1/exclusion': { body: { ...tc, exclusion_state: 'requested' } } })
    render(<ExclusionPanel tc={tc} canRequest canDecide={false} onChanged={() => {}} />)
    await user.selectOptions(screen.getByLabelText('제외 근거'), 'scope')
    await user.type(screen.getByLabelText('제외 사유(필수)'), '1차 인증 범위 밖')
    await user.click(screen.getByRole('button', { name: '제외 요청' }))
    await vi.waitFor(() => expect(calls).toHaveLength(1))
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ action: 'request', reason: '1차 인증 범위 밖', basis: 'scope' })
  })

  it('승인 단계에서는 근거를 다시 보내지 않는다', async () => {
    const user = userEvent.setup()
    const pending = { ...tc, exclusion_state: 'requested' as const, exclusion_reason: '요청 사유', exclusion_basis: 'not_applicable' as const }
    const { calls } = mockApi({ 'POST /api/v1/target-controls/tc-1/exclusion': { body: { ...pending, exclusion_state: 'excluded' } } })
    render(<ExclusionPanel tc={pending} canRequest canDecide onChanged={() => {}} />)
    expect(screen.getByText(/근거: 해당 기능 없음/)).toBeInTheDocument()
    expect(screen.queryByLabelText('제외 근거')).not.toBeInTheDocument()
    await user.type(screen.getByLabelText('제외 사유(필수)'), '확인함')
    await user.click(screen.getByRole('button', { name: '제외 승인' }))
    await vi.waitFor(() => expect(calls).toHaveLength(1))
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ action: 'approve', reason: '확인함' })
  })

  it('승인·반려도 사유가 필요하고 admin에게만 보인다', async () => {
    const user = userEvent.setup()
    const pending = { ...tc, exclusion_state: 'requested' as const, exclusion_reason: '요청 사유' }
    const { fn } = mockApi({})
    const { unmount } = render(<ExclusionPanel tc={pending} canRequest canDecide={false} onChanged={() => {}} />)
    expect(screen.queryByRole('button', { name: '제외 승인' })).not.toBeInTheDocument()
    unmount()
    render(<ExclusionPanel tc={pending} canRequest canDecide onChanged={() => {}} />)
    await user.click(screen.getByRole('button', { name: '제외 승인' }))
    expect(screen.getByRole('alert')).toHaveTextContent('제외 사유를 입력하세요')
    expect(fn).not.toHaveBeenCalled()
  })

  it('viewer(요청·승인 권한 없음)에게는 버튼이 없다', () => {
    render(<ExclusionPanel tc={tc} canRequest={false} canDecide={false} onChanged={() => {}} />)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})

describe('카탈로그 검색 화면', () => {
  it('검색 API가 404면 "검색을 사용할 수 없습니다"를 보여 준다', async () => {
    const user = userEvent.setup()
    seedSession({ orgRole: 'viewer' })
    mockApi({
      'GET /api/v1/me': { body: memberMe('viewer') },
      'GET /api/v1/members': { body: { items: [] } },
    })
    renderApp('/catalog')
    await user.type(await screen.findByLabelText('요구사항 검색'), '패치')
    await user.click(screen.getByRole('button', { name: '검색' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('검색을 사용할 수 없습니다')
  })
})
