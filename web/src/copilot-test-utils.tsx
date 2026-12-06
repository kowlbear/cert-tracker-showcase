import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'
import { AppProviders } from './App'
import { CopilotPanel } from './components/copilot/CopilotPanel'
import { memberMe, seedSession } from './test-utils'

export const MEMBER_ID = '11111111-2222-3333-4444-555555555555'

export function sseFrame(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`
}

/** 테스트가 조각을 직접 흘려 보내는 SSE 응답. 요청 신호가 취소되면 스트림이 AbortError로 끝난다. */
export function controlledStream(signal?: AbortSignal | null) {
  const enc = new TextEncoder()
  let ctrl!: ReadableStreamDefaultController<Uint8Array>
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      ctrl = c
      signal?.addEventListener('abort', () => {
        try {
          c.error(new DOMException('Aborted', 'AbortError'))
        } catch {
          /* 이미 닫힘 */
        }
      })
    },
  })
  return {
    response: new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } }),
    push: (text: string) => ctrl.enqueue(enc.encode(text)),
    close: () => ctrl.close(),
  }
}

export interface Call {
  method: string
  path: string
  body: unknown
  signal?: AbortSignal | null
}

type Reply = { status?: number; body?: unknown }
export interface CopilotMock {
  calls: Call[]
  stream: ReturnType<typeof controlledStream> | null
  /** 메시지 요청이 올 때 만들어질 스트림을 준비한다 */
  onMessage: (fn: (signal?: AbortSignal | null) => Response) => void
}

/** 코파일럿 패널 테스트용 fetch 모킹. handlers 키는 "METHOD /api/v1/경로". */
export function mockCopilotApi(handlers: Record<string, Reply | ((body: unknown) => Reply)> = {}) {
  const calls: Call[] = []
  const state: { messageFn: ((signal?: AbortSignal | null) => Response) | null } = {
    messageFn: null,
  }
  const defaults: Record<string, Reply> = {
    'GET /api/v1/me': { body: memberMe('editor') },
    'GET /api/v1/members': {
      body: { items: [{ member_id: MEMBER_ID, display_name: '가상 담당자', email: 'a@example.invalid', org_role: 'editor' }] },
    },
    'POST /api/v1/copilot/sessions': { status: 201, body: { session_id: 'sess-1', view: {}, started_at: 'x' } },
  }
  const fn = vi.fn((input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input)
    const method = (init.method ?? 'GET').toUpperCase()
    const body = typeof init.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined
    calls.push({ method, path: url, body, signal: init.signal })
    const key = `${method} ${url.split('?')[0]}`
    if (key.endsWith('/messages') && state.messageFn) return Promise.resolve(state.messageFn(init.signal))
    const h = handlers[key] ?? defaults[key]
    const reply = typeof h === 'function' ? h(body) : (h ?? { status: 404, body: { code: 'not_found', message: '없음', request_id: 'r' } })
    return Promise.resolve(
      new Response(JSON.stringify(reply.body ?? {}), {
        status: reply.status ?? 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
  })
  vi.stubGlobal('fetch', fn)
  return {
    calls,
    /** 다음 메시지 요청에 쓸 스트림을 만든다 */
    nextStream() {
      const holder: { s: ReturnType<typeof controlledStream> | null } = { s: null }
      state.messageFn = (signal) => {
        holder.s = controlledStream(signal)
        return holder.s.response
      }
      return holder
    },
    setMessageResponse(fnResp: (signal?: AbortSignal | null) => Response) {
      state.messageFn = fnResp
    },
  }
}

export function renderPanel(
  path = '/',
  role: 'admin' | 'editor' | 'viewer' = 'editor',
  open = true,
) {
  seedSession({ orgRole: role })
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppProviders>
        <CopilotPanel open={open} />
      </AppProviders>
    </MemoryRouter>,
  )
}
