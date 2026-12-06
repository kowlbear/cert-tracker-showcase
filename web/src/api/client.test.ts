import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockApi, resetApiState } from '../test-utils'
import { ApiRequestError, apiFetch, apiFetchBlob, setAuthToken, setUnauthorizedHandler } from './client'

beforeEach(() => resetApiState())
afterEach(() => vi.unstubAllGlobals())

function headersOf(init: RequestInit): Record<string, string> {
  return init.headers as Record<string, string>
}

describe('API 클라이언트', () => {
  it('상대 경로 /api/v1로 요청하고 Bearer 토큰과 X-Request-Id를 붙인다', async () => {
    const { calls } = mockApi({ 'GET /api/v1/me': { body: { ok: 1 } } })
    setAuthToken('tok-1')
    await apiFetch('/me')
    expect(calls[0].path).toBe('/api/v1/me')
    expect(headersOf(calls[0].init).Authorization).toBe('Bearer tok-1')
    expect(headersOf(calls[0].init)['X-Request-Id']).toMatch(/\S{8,}/)
  })

  it('요청마다 다른 요청 ID를 발급한다', async () => {
    const { calls } = mockApi({ 'GET /api/v1/me': { body: {} } })
    await apiFetch('/me')
    await apiFetch('/me')
    expect(headersOf(calls[0].init)['X-Request-Id']).not.toBe(headersOf(calls[1].init)['X-Request-Id'])
  })

  it('쿼리 문자열을 만들고 빈 값은 뺀다', async () => {
    const { calls } = mockApi({ 'GET /api/v1/x': { body: {} } })
    await apiFetch('/x', { query: { a: '가 나', b: undefined, c: '', d: true } })
    expect(calls[0].path).toBe('/api/v1/x?a=%EA%B0%80+%EB%82%98&d=true')
  })

  it('오류 봉투 {code, message, request_id}를 파싱한다', async () => {
    mockApi({
      'GET /api/v1/x': {
        status: 403,
        body: { code: 'forbidden', message: '권한이 없습니다', request_id: 'rid-9' },
      },
    })
    const err = await apiFetch('/x').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiRequestError)
    const e = err as ApiRequestError
    expect([e.status, e.code, e.message, e.requestId]).toEqual([403, 'forbidden', '권한이 없습니다', 'rid-9'])
  })

  it('401이면 로그인으로 보내는 핸들러를 부른다', async () => {
    mockApi({ 'GET /api/v1/x': { status: 401, body: { code: 'unauthorized', message: '로그인 필요', request_id: 'r' } } })
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    await expect(apiFetch('/x')).rejects.toBeInstanceOf(ApiRequestError)
    expect(handler).toHaveBeenCalledTimes(1)
  })

  it('로그인 요청(auth: false)의 401은 핸들러를 부르지 않고 토큰도 붙이지 않는다', async () => {
    const { calls } = mockApi({ 'POST /api/v1/auth/dev-login': { status: 401, body: { code: 'unauthorized', message: 'x', request_id: 'r' } } })
    setAuthToken('tok')
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    await expect(apiFetch('/auth/dev-login', { method: 'POST', json: {}, auth: false })).rejects.toBeInstanceOf(ApiRequestError)
    expect(handler).not.toHaveBeenCalled()
    expect(headersOf(calls[0].init).Authorization).toBeUndefined()
  })

  it('본문이 JSON이 아니어도 상태 코드로 오류를 만든다', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response('<html>', { status: 502 }))))
    const err = (await apiFetch('/x').catch((e: unknown) => e)) as ApiRequestError
    expect([err.status, err.code]).toEqual([502, 'http_502'])
  })

  it('네트워크 오류는 network_error로 바꾼다', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('failed'))))
    const err = (await apiFetch('/x').catch((e: unknown) => e)) as ApiRequestError
    expect(err.code).toBe('network_error')
  })

  it('JSON 본문에는 Content-Type을 붙이고 FormData에는 붙이지 않는다', async () => {
    const { calls } = mockApi({ 'POST /api/v1/a': { body: {} }, 'POST /api/v1/b': { body: {} } })
    await apiFetch('/a', { method: 'POST', json: { k: 1 } })
    await apiFetch('/b', { method: 'POST', form: new FormData() })
    expect(headersOf(calls[0].init)['Content-Type']).toBe('application/json')
    expect(headersOf(calls[1].init)['Content-Type']).toBeUndefined()
  })

  it('apiFetchBlob: 오류 봉투를 ApiRequestError로 바꾸고 401이면 핸들러를 부른다', async () => {
    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)
    mockApi({
      'GET /api/v1/evidence-versions/v1/file': {
        status: 401,
        body: { code: 'unauthorized', message: '로그인이 필요합니다', request_id: 'r-401' },
      },
      'GET /api/v1/audit/export': {
        status: 403,
        body: { code: 'forbidden', message: '권한이 없습니다', request_id: 'r-403' },
      },
    })
    const e401 = (await apiFetchBlob('/evidence-versions/v1/file').catch((e: unknown) => e)) as ApiRequestError
    expect(e401).toBeInstanceOf(ApiRequestError)
    expect([e401.status, e401.code, e401.requestId]).toEqual([401, 'unauthorized', 'r-401'])
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
    const e403 = (await apiFetchBlob('/audit/export').catch((e: unknown) => e)) as ApiRequestError
    expect([e403.status, e403.code]).toEqual([403, 'forbidden'])
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
  })
})
