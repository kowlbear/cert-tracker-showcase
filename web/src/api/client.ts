// API 클라이언트. 주소는 항상 상대 경로(/api/v1)이며 빌드에 굳히지 않는다(nginx·개발 프록시가 넘긴다).

export const API_BASE = '/api/v1'

export class ApiRequestError extends Error {
  status: number
  code: string
  requestId: string | null

  constructor(status: number, code: string, message: string, requestId: string | null) {
    super(message)
    this.name = 'ApiRequestError'
    this.status = status
    this.code = code
    this.requestId = requestId
  }
}

let authToken: string | null = null
let unauthorizedHandler: (() => void) | null = null

export function setAuthToken(token: string | null): void {
  authToken = token
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

export function newRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `req-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  query?: Record<string, string | number | boolean | undefined | null>
  json?: unknown
  form?: FormData
  headers?: Record<string, string>
  /** false면 Bearer를 붙이지 않고, 401이어도 로그인 화면으로 보내지 않는다(로그인 요청용). */
  auth?: boolean
  /** 취소 신호(SSE 스트림·패널 닫기). 취소되면 fetch의 AbortError를 그대로 던진다. */
  signal?: AbortSignal
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  let url = `${API_BASE}${path}`
  if (query) {
    const params = new URLSearchParams()
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== '') params.set(key, String(value))
    }
    const qs = params.toString()
    if (qs) url += `?${qs}`
  }
  return url
}

async function readError(res: Response, requestId: string): Promise<ApiRequestError> {
  const headerId = res.headers.get('X-Request-Id') ?? requestId
  try {
    const body = (await res.json()) as { code?: unknown; message?: unknown; request_id?: unknown }
    const code = typeof body.code === 'string' ? body.code : `http_${res.status}`
    const message =
      typeof body.message === 'string' ? body.message : `요청이 실패했습니다(${res.status})`
    const rid = typeof body.request_id === 'string' ? body.request_id : headerId
    return new ApiRequestError(res.status, code, message, rid)
  } catch {
    return new ApiRequestError(
      res.status,
      `http_${res.status}`,
      `요청이 실패했습니다(${res.status})`,
      headerId,
    )
  }
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const res = await request(path, options)
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

export interface BlobResult {
  blob: Blob
  sha256: string | null
}

/** 파일 내려받기·CSV처럼 JSON이 아닌 응답. 인증 헤더가 필요해 fetch → Blob으로 받는다. */
export async function apiFetchBlob(
  path: string,
  options: RequestOptions = {},
): Promise<BlobResult> {
  const res = await request(path, options)
  return { blob: await res.blob(), sha256: res.headers.get('X-Content-SHA256') }
}

/** 응답 본문을 스트림으로 읽어야 할 때(SSE). 인증·요청 ID·오류 봉투 처리는 다른 요청과 같다. */
export function apiFetchStream(path: string, options: RequestOptions = {}): Promise<Response> {
  return request(path, options)
}

async function request(path: string, options: RequestOptions): Promise<Response> {
  const { method = 'GET', query, json, form, headers = {}, auth = true, signal } = options
  const requestId = newRequestId()
  const finalHeaders: Record<string, string> = { 'X-Request-Id': requestId, ...headers }
  if (auth && authToken) finalHeaders.Authorization = `Bearer ${authToken}`
  let body: BodyInit | undefined
  if (form) {
    body = form // multipart 경계는 브라우저가 정한다
  } else if (json !== undefined) {
    finalHeaders['Content-Type'] = 'application/json'
    body = JSON.stringify(json)
  }

  let res: Response
  try {
    res = await fetch(buildUrl(path, query), { method, headers: finalHeaders, body, signal })
  } catch (err) {
    if (signal?.aborted) throw err
    throw new ApiRequestError(0, 'network_error', '서버에 연결할 수 없습니다', requestId)
  }
  if (!res.ok) {
    const err = await readError(res, requestId)
    if (res.status === 401 && auth) unauthorizedHandler?.()
    throw err
  }
  return res
}

/** 사용자에게 보여 줄 오류 문장. 요청 ID가 있으면 붙인다. */
export function describeError(err: unknown): string {
  if (err instanceof ApiRequestError) {
    return err.requestId ? `${err.message} (요청 ID: ${err.requestId})` : err.message
  }
  return err instanceof Error ? err.message : '알 수 없는 오류가 발생했습니다'
}
