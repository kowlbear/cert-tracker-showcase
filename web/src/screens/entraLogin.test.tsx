import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App, { AppProviders } from '../App'
import { resetEntraForTests } from '../lib/entraAuth'
import { memberMe, mockApi, renderApp, resetApiState, seedSession } from '../test-utils'

const msal = vi.hoisted(() => ({
  configs: [] as unknown[],
  // 로그아웃 리디렉트가 남기는 interaction 표시(signout). handleRedirectPromise만 지운다(실제 MSAL과 같다)
  signoutFlag: false,
  order: [] as string[],
  initialize: vi.fn(() => Promise.resolve()),
  loginRedirect: vi.fn((): Promise<unknown> => Promise.resolve()),
  logoutRedirect: vi.fn<(req?: unknown) => Promise<void>>(() => Promise.resolve()),
  clearCache: vi.fn(() => Promise.resolve()),
  handleRedirectPromise: vi.fn((): Promise<unknown> => Promise.resolve(null)),
}))

vi.mock('@azure/msal-browser', () => ({
  PublicClientApplication: class {
    constructor(config: unknown) {
      msal.configs.push(config)
    }
    initialize = msal.initialize
    loginRedirect = msal.loginRedirect
    logoutRedirect = msal.logoutRedirect
    clearCache = msal.clearCache
    handleRedirectPromise = msal.handleRedirectPromise
  },
}))

const ENTRA = {
  mode: 'entra',
  entra: {
    tenant_subdomain: 'contoso',
    client_id: 'client-1',
    authority: 'https://contoso.ciamlogin.com/',
  },
}
const ID_TOKEN = 'header.payload.signature-id-token'
const SESSION = { access_token: 'app-token', token_type: 'bearer', expires_in: 60, org_role: 'editor' }
const DASHBOARD = {
  today: '2026-12-10',
  deadline_window_days: 14,
  targets: [],
  due_soon: [],
  pending_approval_count: 0,
  pending_exclusion_count: 0,
}
const home = {
  'GET /api/v1/me': { body: memberMe('editor') },
  'GET /api/v1/members': { body: { items: [] } },
  'GET /api/v1/dashboard': { body: DASHBOARD },
}
const err = (status: number, code: string, message: string) => ({
  status,
  body: { code, message, request_id: 'req-123' },
})

beforeEach(() => {
  resetApiState()
  resetEntraForTests()
  msal.configs.length = 0
  for (const f of [msal.initialize, msal.loginRedirect, msal.logoutRedirect, msal.clearCache]) f.mockClear()
  msal.signoutFlag = false
  msal.order.length = 0
  msal.loginRedirect.mockReset().mockImplementation(() => {
    msal.order.push('loginRedirect')
    return msal.signoutFlag
      ? Promise.reject(new Error('interaction_in_progress'))
      : Promise.resolve()
  })
  msal.logoutRedirect.mockReset().mockImplementation(() => {
    msal.signoutFlag = true
    return Promise.resolve()
  })
  msal.handleRedirectPromise.mockReset().mockImplementation(() => {
    msal.order.push('handleRedirectPromise')
    msal.signoutFlag = false
    return Promise.resolve(null)
  })
})
afterEach(() => vi.unstubAllGlobals())

describe('Entra 로그인 화면', () => {
  it('entra 모드면 버튼 하나로 MSAL 리디렉트 로그인을 시작한다', async () => {
    const user = userEvent.setup()
    mockApi({ 'GET /api/v1/auth/config': { body: ENTRA } })
    renderApp('/login')
    await user.click(await screen.findByRole('button', { name: '회사 계정으로 로그인' }))
    await waitFor(() => expect(msal.loginRedirect).toHaveBeenCalledTimes(1))
    expect(msal.loginRedirect).toHaveBeenCalledWith({ scopes: ['openid', 'profile', 'email'] })
    const cfg = msal.configs[0] as { auth: Record<string, unknown>; cache: Record<string, unknown> }
    expect(cfg.auth.clientId).toBe('client-1')
    expect(cfg.auth.authority).toBe('https://contoso.ciamlogin.com/')
    expect(cfg.auth.knownAuthorities).toEqual(['contoso.ciamlogin.com'])
    expect(cfg.auth.redirectUri).toBe(`${window.location.origin}/auth/callback`)
    expect(cfg.cache.cacheLocation).toBe('memoryStorage')
    expect(screen.queryByLabelText('이메일')).not.toBeInTheDocument()
  })

  it('MSAL을 시작하지 못하면 원인 코드 없이 한국어 오류를 보여 준다', async () => {
    const user = userEvent.setup()
    msal.loginRedirect.mockRejectedValueOnce(new Error('interaction_in_progress AADSTS50011'))
    mockApi({ 'GET /api/v1/auth/config': { body: ENTRA } })
    renderApp('/login')
    await user.click(await screen.findByRole('button', { name: '회사 계정으로 로그인' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('로그인 화면으로 이동하지 못했습니다')
    expect(alert).not.toHaveTextContent('AADSTS')
    expect(screen.getByRole('button', { name: '회사 계정으로 로그인' })).toBeEnabled()
  })

  it('dev 모드면 개발용 로그인 화면이고 MSAL을 만들지 않는다', async () => {
    mockApi({ 'GET /api/v1/auth/config': { body: { mode: 'dev', entra: null } } })
    renderApp('/login')
    expect(await screen.findByRole('heading', { name: '개발용 로그인' })).toBeInTheDocument()
    expect(msal.configs).toHaveLength(0)
  })

  it('설정을 못 불러오면 오류와 다시 시도를 보여 준다', async () => {
    const user = userEvent.setup()
    let n = 0
    mockApi({
      'GET /api/v1/auth/config': () => {
        n += 1
        return n === 1 ? err(500, 'internal_error', '서버 오류') : { body: ENTRA }
      },
    })
    renderApp('/login')
    expect(await screen.findByRole('alert')).toHaveTextContent('req-123')
    await user.click(screen.getByRole('button', { name: '다시 시도' }))
    expect(await screen.findByRole('button', { name: '회사 계정으로 로그인' })).toBeInTheDocument()
  })

  it('entra 모드인데 공개 설정이 비어 있으면 안내한다', async () => {
    mockApi({ 'GET /api/v1/auth/config': { body: { mode: 'entra', entra: null } } })
    renderApp('/login')
    expect(await screen.findByRole('alert')).toHaveTextContent('로그인 설정이 아직 준비되지 않았습니다')
  })
})

describe('Entra 리디렉트 복귀', () => {
  it('ID 토큰을 API에 보내 앱 세션을 만들고 대시보드로 간다', async () => {
    msal.handleRedirectPromise.mockResolvedValue({ idToken: ID_TOKEN })
    const { calls } = mockApi({
      'GET /api/v1/auth/config': { body: ENTRA },
      'POST /api/v1/auth/entra/login': { body: SESSION },
      ...home,
    })
    renderApp('/auth/callback')
    expect(await screen.findByRole('heading', { name: '대시보드' })).toBeInTheDocument()
    const post = calls.find((c) => c.method === 'POST')!
    expect(post.path).toBe('/api/v1/auth/entra/login')
    expect(JSON.parse(String(post.init.body))).toEqual({ id_token: ID_TOKEN })
    expect(JSON.parse(sessionStorage.getItem('ct.session')!).token).toBe('app-token')
    // 토큰은 localStorage·URL·앱 세션 저장소에 남지 않는다
    expect(localStorage.length).toBe(0)
    expect(window.location.href).not.toContain(ID_TOKEN)
    expect(sessionStorage.getItem('ct.session')).not.toContain(ID_TOKEN)
    expect(sessionStorage.getItem('ct.entra.intent')).toBeNull()
  })

  it('플랫폼 로그인으로 시작했으면 플랫폼 엔드포인트를 부른다', async () => {
    const user = userEvent.setup()
    mockApi({ 'GET /api/v1/auth/config': { body: ENTRA } })
    renderApp('/login')
    await user.click(await screen.findByRole('button', { name: /플랫폼 계정/ }))
    await waitFor(() => expect(msal.loginRedirect).toHaveBeenCalled())
    expect(JSON.parse(sessionStorage.getItem('ct.entra.intent')!)).toEqual({ kind: 'platform' })

    vi.unstubAllGlobals()
    resetEntraForTests()
    msal.handleRedirectPromise.mockResolvedValue({ idToken: ID_TOKEN })
    const { calls } = mockApi({
      'GET /api/v1/auth/config': { body: ENTRA },
      'POST /api/v1/auth/entra/login/platform': {
        body: { access_token: 't', token_type: 'bearer', expires_in: 60, platform_roles: ['operator'] },
      },
      'GET /api/v1/me': { body: { kind: 'platform', email: 'op@example.invalid', platform_roles: ['operator'] } },
      'GET /api/v1/profiles': { body: { items: [] } },
    })
    renderApp('/auth/callback')
    expect(await screen.findByRole('heading', { name: '운영자' })).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')!.path).toBe('/api/v1/auth/entra/login/platform')
  })

  it('로그인을 취소하거나 실패하면 원인 코드 없이 다시 시도를 안내한다', async () => {
    msal.handleRedirectPromise.mockRejectedValue(new Error('access_denied AADSTS65004'))
    const { calls } = mockApi({ 'GET /api/v1/auth/config': { body: ENTRA } })
    renderApp('/auth/callback')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('로그인하지 못했습니다')
    expect(alert).not.toHaveTextContent('AADSTS')
    expect(screen.getByRole('link', { name: /다시 시도/ })).toHaveAttribute('href', '/login')
    expect(calls.some((c) => c.method === 'POST')).toBe(false)
    expect(sessionStorage.getItem('ct.session')).toBeNull()
  })

  it('API가 거부하면 메시지와 request_id를 보여 준다(원인 코드는 숨김)', async () => {
    msal.handleRedirectPromise.mockResolvedValue({ idToken: ID_TOKEN })
    mockApi({
      'GET /api/v1/auth/config': { body: ENTRA },
      'POST /api/v1/auth/entra/login': err(401, 'unauthorized', '로그인할 수 없습니다'),
    })
    renderApp('/auth/callback')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('로그인할 수 없습니다')
    expect(alert).toHaveTextContent('req-123')
    expect(alert).not.toHaveTextContent('unauthorized')
    expect(sessionStorage.getItem('ct.session')).toBeNull()
  })

  it('여러 회사에 속하면(409) 안내하고 회사 ID를 정해 보내지 않는다', async () => {
    msal.handleRedirectPromise.mockResolvedValue({ idToken: ID_TOKEN })
    const { calls } = mockApi({
      'GET /api/v1/auth/config': { body: ENTRA },
      'POST /api/v1/auth/entra/login': err(
        409,
        'organization_selection_required',
        '여러 회사에 속해 있습니다. 로그인 때 organization_id를 함께 보내세요',
      ),
    })
    renderApp('/auth/callback')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('여러 회사에 속해 있어')
    expect(alert).toHaveTextContent('req-123')
    expect(screen.queryByRole('radio')).not.toBeInTheDocument()
    expect(calls.filter((c) => c.method === 'POST')).toHaveLength(1)
  })

  it('리디렉트로 온 것이 아니면 로그인 화면으로 돌려보낸다', async () => {
    mockApi({ 'GET /api/v1/auth/config': { body: ENTRA } })
    renderApp('/auth/callback')
    expect(await screen.findByRole('button', { name: '회사 계정으로 로그인' })).toBeInTheDocument()
  })
})

describe('Entra 초대 수락', () => {
  it('초대 링크에서 Entra 로그인으로 나갔다가 돌아와 id_token과 함께 수락한다', async () => {
    const user = userEvent.setup()
    mockApi({ 'GET /api/v1/auth/config': { body: ENTRA } })
    renderApp('/invite?token=inv.tok.en')
    await user.type(await screen.findByLabelText('표시 이름(선택)'), '신규')
    await user.click(screen.getByRole('button', { name: '회사 계정으로 로그인하고 수락' }))
    await waitFor(() => expect(msal.loginRedirect).toHaveBeenCalled())
    expect(localStorage.length).toBe(0)

    vi.unstubAllGlobals()
    resetEntraForTests()
    msal.handleRedirectPromise.mockResolvedValue({ idToken: ID_TOKEN })
    const { calls } = mockApi({
      'GET /api/v1/auth/config': { body: ENTRA },
      'POST /api/v1/invitations/accept': { body: SESSION },
      ...home,
    })
    renderApp('/auth/callback')
    expect(await screen.findByRole('heading', { name: '대시보드' })).toBeInTheDocument()
    const post = calls.find((c) => c.method === 'POST')!
    expect(JSON.parse(String(post.init.body))).toEqual({
      token: 'inv.tok.en',
      display_name: '신규',
      id_token: ID_TOKEN,
    })
    expect(sessionStorage.getItem('ct.entra.intent')).toBeNull() // 초대 토큰은 쓰고 나면 지운다
  })
})

describe('Entra 로그아웃', () => {
  it('앱 세션을 끝내고 계정 힌트 없이 Entra 로그아웃으로 보낸다', async () => {
    const user = userEvent.setup()
    seedSession({ orgRole: 'editor' })
    mockApi({ 'GET /api/v1/auth/config': { body: ENTRA }, ...home })
    renderApp('/')
    await user.click(await screen.findByRole('button', { name: '로그아웃' }))
    expect(sessionStorage.getItem('ct.session')).toBeNull()
    await waitFor(() => expect(msal.logoutRedirect).toHaveBeenCalledTimes(1))
    expect(msal.logoutRedirect).toHaveBeenCalledWith({
      postLogoutRedirectUri: `${window.location.origin}/login`,
    })
  })

  it('로그아웃 뒤 돌아온 같은 탭에서 다시 로그인할 수 있다(signout 표시를 먼저 지운다)', async () => {
    const user = userEvent.setup()
    seedSession({ orgRole: 'editor' })
    mockApi({ 'GET /api/v1/auth/config': { body: ENTRA }, ...home })
    const first = renderApp('/')
    await user.click(await screen.findByRole('button', { name: '로그아웃' }))
    await waitFor(() => expect(msal.signoutFlag).toBe(true))

    // 로그아웃 페이지에서 /login으로 돌아온 새 페이지 로드
    first.unmount()
    resetEntraForTests()
    mockApi({ 'GET /api/v1/auth/config': { body: ENTRA } })
    renderApp('/login')
    await user.click(await screen.findByRole('button', { name: '회사 계정으로 로그인' }))
    await waitFor(() => expect(msal.loginRedirect).toHaveBeenCalledTimes(1))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(msal.order).toEqual(['handleRedirectPromise', 'loginRedirect'])
  })

  it('dev 모드의 로그아웃은 MSAL을 건드리지 않는다', async () => {
    const user = userEvent.setup()
    seedSession({ orgRole: 'editor' })
    mockApi({ 'GET /api/v1/auth/config': { body: { mode: 'dev', entra: null } }, ...home })
    renderApp('/')
    await user.click(await screen.findByRole('button', { name: '로그아웃' }))
    expect(await screen.findByRole('heading', { name: '개발용 로그인' })).toBeInTheDocument()
    expect(msal.configs).toHaveLength(0)
  })
})

describe('토큰 취급·단일 처리', () => {
  it('MSAL은 메모리 캐시·offline_access 없이 설정되고, 교환 뒤 캐시를 비운다', async () => {
    msal.handleRedirectPromise.mockResolvedValue({ idToken: ID_TOKEN })
    mockApi({
      'GET /api/v1/auth/config': { body: ENTRA },
      'POST /api/v1/auth/entra/login': { body: SESSION },
      ...home,
    })
    renderApp('/auth/callback')
    expect(await screen.findByRole('heading', { name: '대시보드' })).toBeInTheDocument()
    await waitFor(() => expect(msal.clearCache).toHaveBeenCalledTimes(1))
    const cfg = msal.configs[0] as { auth: Record<string, unknown>; cache: Record<string, unknown> }
    expect(cfg.cache.cacheLocation).toBe('memoryStorage')
    expect(cfg.auth.OIDCOptions).toEqual({ defaultScopes: ['openid', 'profile'] })
  })

  it('실패해도 캐시를 비우고 intent(초대 토큰)를 지운다', async () => {
    sessionStorage.setItem('ct.entra.intent', JSON.stringify({ kind: 'invite', inviteToken: 'inv.tok.en' }))
    msal.handleRedirectPromise.mockRejectedValue(new Error('access_denied'))
    mockApi({ 'GET /api/v1/auth/config': { body: ENTRA } })
    renderApp('/auth/callback')
    await screen.findByRole('alert')
    expect(sessionStorage.getItem('ct.entra.intent')).toBeNull()
    await waitFor(() => expect(msal.clearCache).toHaveBeenCalled())
  })

  it('API가 거부해도 intent를 지운다', async () => {
    sessionStorage.setItem('ct.entra.intent', JSON.stringify({ kind: 'invite', inviteToken: 'inv.tok.en' }))
    msal.handleRedirectPromise.mockResolvedValue({ idToken: ID_TOKEN })
    mockApi({
      'GET /api/v1/auth/config': { body: ENTRA },
      'POST /api/v1/invitations/accept': err(401, 'unauthorized', '유효하지 않은 초대 링크입니다'),
    })
    renderApp('/auth/callback')
    await screen.findByRole('alert')
    expect(sessionStorage.getItem('ct.entra.intent')).toBeNull()
  })

  it('loginRedirect가 실패하면 초대 토큰이 든 intent를 남기지 않는다', async () => {
    const user = userEvent.setup()
    msal.loginRedirect.mockRejectedValueOnce(new Error('boom'))
    mockApi({ 'GET /api/v1/auth/config': { body: ENTRA } })
    renderApp('/invite?token=inv.tok.en')
    await user.click(await screen.findByRole('button', { name: '회사 계정으로 로그인하고 수락' }))
    await screen.findByRole('alert')
    expect(sessionStorage.getItem('ct.entra.intent')).toBeNull()
  })

  it('StrictMode에서도 복귀 처리와 API 교환은 한 번만 한다', async () => {
    msal.handleRedirectPromise.mockResolvedValue({ idToken: ID_TOKEN })
    const { calls } = mockApi({
      'GET /api/v1/auth/config': { body: ENTRA },
      'POST /api/v1/auth/entra/login': { body: SESSION },
      ...home,
    })
    render(
      <StrictMode>
        <MemoryRouter initialEntries={['/auth/callback']}>
          <AppProviders>
            <App />
          </AppProviders>
        </MemoryRouter>
      </StrictMode>,
    )
    expect(await screen.findByRole('heading', { name: '대시보드' })).toBeInTheDocument()
    expect(msal.handleRedirectPromise).toHaveBeenCalledTimes(1)
    expect(calls.filter((c) => c.method === 'POST')).toHaveLength(1)
  })

  it('설정 조회가 404여도 dev로 대체하지 않고 오류와 다시 시도를 보여 준다', async () => {
    mockApi({ 'GET /api/v1/auth/config': err(404, 'not_found', '없음') })
    renderApp('/login')
    expect(await screen.findByRole('button', { name: '다시 시도' })).toBeInTheDocument()
    expect(screen.queryByLabelText('이메일')).not.toBeInTheDocument()
  })
})
