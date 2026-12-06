import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'
import App, { AppProviders } from './App'
import { setAuthToken, setUnauthorizedHandler } from './api/client'

export interface MockReply {
  status?: number
  body?: unknown
}
export type MockHandler = MockReply | ((req: { url: string; init: RequestInit }) => MockReply)

export interface FetchCall {
  method: string
  path: string // 쿼리 포함
  init: RequestInit
}

/** fetch를 모킹한다. 키는 "METHOD /api/v1/경로"(쿼리 제외). 등록되지 않은 요청은 404. */
export function mockApi(userHandlers: Record<string, MockHandler>) {
  // 로그인 화면이 읽는 공개 설정은 기본이 dev 모드다(테스트가 따로 지정하면 그것을 쓴다)
  const handlers: Record<string, MockHandler> = {
    'GET /api/v1/auth/config': { body: { mode: 'dev', entra: null } },
    ...userHandlers,
  }
  const calls: FetchCall[] = []
  const fn = vi.fn((input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input)
    const method = (init.method ?? 'GET').toUpperCase()
    calls.push({ method, path: url, init })
    const key = `${method} ${url.split('?')[0]}`
    const h = handlers[key]
    const reply: MockReply = h
      ? typeof h === 'function'
        ? h({ url, init })
        : h
      : { status: 404, body: { code: 'not_found', message: '없음', request_id: 'r-404' } }
    const status = reply.status ?? 200
    return Promise.resolve(
      new Response(JSON.stringify(reply.body ?? {}), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
  })
  vi.stubGlobal('fetch', fn)
  return { fn, calls }
}

export function resetApiState() {
  setAuthToken(null)
  setUnauthorizedHandler(null)
  try {
    sessionStorage.clear()
  } catch {
    /* 무시 */
  }
}

export function seedSession(info: {
  kind?: 'member' | 'platform'
  orgRole?: 'admin' | 'editor' | 'viewer'
  platformRoles?: string[]
}) {
  sessionStorage.setItem(
    'ct.session',
    JSON.stringify({
      token: 'test-token',
      kind: info.kind ?? 'member',
      orgRole: info.orgRole,
      platformRoles: info.platformRoles ?? [],
    }),
  )
}

export function memberMe(role: 'admin' | 'editor' | 'viewer', orgName = '테스트 회사') {
  return {
    kind: 'member',
    member_id: '00000000-0000-0000-0000-0000000000aa',
    display_name: '테스터',
    org_role: role,
    organization: { id: '00000000-0000-0000-0000-0000000000bb', name: orgName },
  }
}

export function renderApp(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppProviders>
        <App />
      </AppProviders>
    </MemoryRouter>,
  )
}

export function renderWithRouter(ui: ReactElement, path = '/') {
  return render(<MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>)
}
