import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Link, MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppProviders } from '../../App'
import { controlledStream, mockCopilotApi, renderPanel, sseFrame } from '../../copilot-test-utils'
import { memberMe, renderApp, resetApiState, seedSession } from '../../test-utils'
import { CopilotPanel } from './CopilotPanel'

beforeEach(() => {
  resetApiState()
  try {
    localStorage.clear()
  } catch {
    /* 무시 */
  }
})
afterEach(() => vi.unstubAllGlobals())

const token = (text: string) => sseFrame('token', { text, request_id: 'r' })
const done = () => sseFrame('done', { message_id: 'm-1', coverage: { requested: 1, failed: [] }, request_id: 'r' })
const cite = (type: string, id: string, title = '') => sseFrame('citation', { type, id, title, request_id: 'r' })

async function ask(user: ReturnType<typeof userEvent.setup>, text: string) {
  await user.type(screen.getByRole('textbox', { name: '코파일럿에 질문' }), text)
  await user.keyboard('{Enter}')
}

function renderWithNav(startPath: string) {
  seedSession({ orgRole: 'editor' })
  return render(
    <MemoryRouter initialEntries={[startPath]}>
      <AppProviders>
        <Link to="/targets/T-OTHER">다른 목표로</Link>
        <CopilotPanel open />
      </AppProviders>
    </MemoryRouter>,
  )
}

describe('근거 칩', () => {
  it('질문을 보낼 때의 화면 문맥으로 경로를 만들어, 답변 뒤 화면이 바뀌어도 불변이다', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    renderWithNav('/targets/T-A')
    await ask(user, 'q')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() => s.s!.push(token('답') + cite('control', 'CR 1.7', '비밀번호 인증 강도') + done()))
    const link = await screen.findByRole('link', { name: '[요구사항 CR 1.7]' })
    expect(link).toHaveAttribute('href', '/targets/T-A/controls/CR%201.7')
    await user.click(screen.getByRole('link', { name: '다른 목표로' }))
    expect(screen.getByTestId('copilot-context')).toHaveTextContent('T-OTHER')
    expect(screen.getByRole('link', { name: '[요구사항 CR 1.7]' })).toHaveAttribute(
      'href',
      '/targets/T-A/controls/CR%201.7',
    )
  })

  it('보낼 때 목표가 없었으면 카탈로그 경로이고, 칩 문구는 코드 표기 + 제목 보조 문구', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    renderWithNav('/')
    await ask(user, 'q')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() =>
      s.s!.push(
        token('답') +
          cite('control', 'CR 1.7', '비밀번호 인증 강도') +
          cite('target', 'T-SDLA', '전사 보안 개발') +
          cite('evidence', 'EV-0008 v2', '위협 모델') +
          cite('weird', 'X-1', '이상한 유형') +
          done(),
      ),
    )
    const list = await screen.findByRole('list', { name: '근거' })
    expect(within(list).getByRole('link', { name: '[요구사항 CR 1.7]' })).toHaveAttribute('href', '/controls/CR%201.7')
    const t = within(list).getByRole('link', { name: '[목표 T-SDLA]' })
    expect(t).toHaveAttribute('href', '/targets/T-SDLA')
    expect(t).toHaveAttribute('title', '전사 보안 개발')
    expect(within(list).getByRole('link', { name: '[증적 EV-0008]' })).toHaveAttribute('href', '/evidence/EV-0008')
    expect(within(list).getByText('위협 모델')).toBeInTheDocument()
    // 모르는 유형은 링크가 아닌 텍스트
    expect(within(list).getByText('[근거 X-1]').closest('a')).toBeNull()
    expect(list.textContent).not.toContain('undefined')
  })

  it('커버리지 실패의 도구 이름은 한국어 라벨로 보인다', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, 'q')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() =>
      s.s!.push(
        token('답') +
          sseFrame('done', {
            message_id: 'm',
            coverage: { requested: 3, failed: ['list_deadlines', 'weird_tool'] },
            request_id: 'r',
          }),
      ),
    )
    expect(await screen.findByText('기한')).toBeInTheDocument()
    expect(screen.getByText('일부 조회')).toBeInTheDocument()
    expect(screen.queryByText('list_deadlines')).not.toBeInTheDocument()
  })
})

describe('세션·스트림 수명', () => {
  it('로그아웃하면 진행 중인 요청을 abort하고 대화를 지운다', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    seedSession({ orgRole: 'editor' })
    renderApp('/')
    await ask(user, '지워질 질문')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() => s.s!.push(token('진행 중 답')))
    await screen.findByText('진행 중 답')
    const call = api.calls.find((c) => c.path.endsWith('/messages'))!
    await user.click(screen.getByRole('button', { name: '로그아웃' }))
    expect(call.signal?.aborted).toBe(true)
    expect(screen.queryByText('진행 중 답')).not.toBeInTheDocument()
    expect(screen.queryByText('지워질 질문')).not.toBeInTheDocument()
    expect(screen.getByText('로그인하면 코파일럿을 쓸 수 있습니다.')).toBeInTheDocument()
  })

  it('중지한 뒤 늦게 도착한 이전 스트림의 이벤트가 새 턴에 섞이지 않는다', async () => {
    const api = mockCopilotApi()
    // 첫 요청은 abort 신호에 반응하지 않는 스트림(늦은 이벤트를 흉내), 둘째는 정상 스트림
    const enc = new TextEncoder()
    let oldCtrl!: ReadableStreamDefaultController<Uint8Array>
    const second: { s: ReturnType<typeof controlledStream> | null } = { s: null }
    let n = 0
    api.setMessageResponse((signal) => {
      n += 1
      if (n === 1) {
        const body = new ReadableStream<Uint8Array>({ start: (c) => (oldCtrl = c) })
        return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
      }
      second.s = controlledStream(signal)
      return second.s.response
    })
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, '첫 질문')
    await waitFor(() => expect(oldCtrl).toBeDefined())
    await user.click(screen.getByRole('button', { name: '중지' }))
    await screen.findByText('답변을 중지했습니다.')
    await ask(user, '둘째 질문')
    await waitFor(() => expect(second.s).not.toBeNull())
    act(() => {
      oldCtrl.enqueue(enc.encode(token('옛 스트림 조각') + done()))
      second.s!.push(token('새 답변') + done())
    })
    await screen.findByText('새 답변')
    expect(screen.queryByText(/옛 스트림 조각/)).not.toBeInTheDocument()
  })

  it('[중지]를 세션 생성 중에 눌러도 만들어진 세션은 다음 질문에 쓴다', async () => {
    let release!: () => void
    const gate = new Promise<void>((r) => (release = r))
    const api = mockCopilotApi()
    const original = globalThis.fetch
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        if (String(input) === '/api/v1/copilot/sessions') await gate
        return original(input, init)
      }),
    )
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, '첫 질문')
    await user.click(await screen.findByRole('button', { name: '중지' }))
    release()
    await screen.findByText('답변을 중지했습니다.')
    await ask(user, '둘째 질문')
    await waitFor(() => expect(s.s).not.toBeNull())
    expect(api.calls.filter((c) => c.path === '/api/v1/copilot/sessions')).toHaveLength(1)
    expect(api.calls.find((c) => c.path.endsWith('/messages'))!.path).toBe(
      '/api/v1/copilot/sessions/sess-1/messages',
    )
  })

  it('이전 답변이 스트리밍 중이면 오류 턴의 [다시 시도]가 꺼진다', async () => {
    const api = mockCopilotApi()
    const s1 = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, '첫 질문')
    await waitFor(() => expect(s1.s).not.toBeNull())
    act(() => s1.s!.push(sseFrame('error', { code: 'LLM_UNAVAILABLE', message: 'x', retryable: true, request_id: 'r' })))
    const retry = await screen.findByRole('button', { name: '다시 시도' })
    expect(retry).toBeEnabled()
    const s2 = api.nextStream()
    await ask(user, '둘째 질문')
    await waitFor(() => expect(s2.s).not.toBeNull())
    expect(screen.getByRole('button', { name: '다시 시도' })).toBeDisabled()
  })
})

describe('스트림 요청의 비-200 응답', () => {
  it('401이면 세션을 비우고 로그인 안내로 돌아간다', async () => {
    const api = mockCopilotApi()
    api.setMessageResponse(
      () =>
        new Response(JSON.stringify({ code: 'unauthorized', message: '인증이 필요합니다', request_id: 'r' }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        }),
    )
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, 'q')
    expect(await screen.findByText('로그인하면 코파일럿을 쓸 수 있습니다.')).toBeInTheDocument()
  })

  it('404면 세션을 버리고 [다시 시도]가 새 세션을 만든다', async () => {
    const api = mockCopilotApi()
    let n = 0
    api.setMessageResponse(() => {
      n += 1
      return new Response(JSON.stringify({ code: 'not_found', message: 'x', request_id: 'r' }), {
        status: 404,
        headers: { 'Content-Type': 'application/json' },
      })
    })
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, 'q')
    expect(await screen.findByRole('alert')).toHaveTextContent('코파일럿 세션을 찾을 수 없습니다.')
    await user.click(screen.getByRole('button', { name: '다시 시도' }))
    await waitFor(() => expect(n).toBe(2))
    expect(api.calls.filter((c) => c.path === '/api/v1/copilot/sessions')).toHaveLength(2)
  })

  it('422는 서버 메시지를 보이고 [다시 시도]는 없다', async () => {
    const api = mockCopilotApi()
    api.setMessageResponse(
      () =>
        new Response(JSON.stringify({ code: 'validation_error', message: '질문이 올바르지 않습니다', request_id: 'r' }), {
          status: 422,
          headers: { 'Content-Type': 'application/json' },
        }),
    )
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, 'q')
    expect(await screen.findByRole('alert')).toHaveTextContent('질문이 올바르지 않습니다')
    expect(screen.queryByRole('button', { name: '다시 시도' })).not.toBeInTheDocument()
  })
})

describe('제안 카드: 내용 조회', () => {
  const proposalFrame = sseFrame('proposal', {
    proposal_id: 'p-1',
    kind: 'task',
    summary: { target_code: 'T-A', control_code: 'CR 1.7' },
    status: 'pending',
    expires_at: '2026-12-11T00:00:00Z',
    request_id: 'r',
  })
  const detail = {
    proposal_id: 'p-1',
    kind: 'task',
    status: 'pending',
    target_code: 'T-A',
    control_code: 'CR 1.7',
    summary: { target_code: 'T-A', control_code: 'CR 1.7', title: '검증 테스트', due_date: '2026-12-20' },
  }

  async function open(getReply: () => { status?: number; body?: unknown }) {
    const api = mockCopilotApi({
      'GET /api/v1/me': { body: memberMe('editor') },
      'GET /api/v1/copilot/proposals/p-1': getReply as never,
    })
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, '작업 만들어줘')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() => s.s!.push(token('제안') + proposalFrame + done()))
    await screen.findByRole('region', { name: '작업 만들기 제안' })
    return { api, user }
  }

  it('조회가 실패하면 [확인]이 꺼지고 [다시 불러오기]로 복구하며 [취소]는 가능하다', async () => {
    let ok = false
    const { user } = await open(() =>
      ok ? { body: detail } : { status: 500, body: { code: 'x', message: 'x', request_id: 'r' } },
    )
    expect(await screen.findByText(/내용을 불러오지 못했습니다/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '확인' })).toBeDisabled()
    expect(screen.getByRole('button', { name: '취소' })).toBeEnabled()
    ok = true
    await user.click(screen.getByRole('button', { name: '다시 불러오기' }))
    expect(await screen.findByText('검증 테스트')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '확인' })).toBeEnabled()
    expect(screen.queryByText(/내용을 불러오지 못했습니다/)).not.toBeInTheDocument()
  })

  it('불러오는 동안에는 [확인]이 꺼져 있다', async () => {
    let resolve!: (r: Response) => void
    const pending = new Promise<Response>((r) => (resolve = r))
    const api = mockCopilotApi({ 'GET /api/v1/me': { body: memberMe('editor') } })
    const base = globalThis.fetch
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
        String(input) === '/api/v1/copilot/proposals/p-1' ? pending : base(input, init),
      ),
    )
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, 'q')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() => s.s!.push(token('제안') + proposalFrame + done()))
    await screen.findByRole('region', { name: '작업 만들기 제안' })
    expect(screen.getByRole('button', { name: '확인' })).toBeDisabled()
    await act(async () => {
      resolve(new Response(JSON.stringify(detail), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    })
    await waitFor(() => expect(screen.getByRole('button', { name: '확인' })).toBeEnabled())
  })

  it.each([
    ['accepted', /반영되었습니다/],
    ['rejected', /제안을 취소했습니다/],
    ['expired', /만료되어 반영하지 않았습니다/],
  ])('조회한 status가 %s면 바로 정리된 상태로 보이고 버튼이 없다', async (status, text) => {
    await open(() => ({ body: { ...detail, status, result_id: status === 'accepted' ? 't-1' : null } }))
    expect(await screen.findByText(text)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '확인' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '취소' })).not.toBeInTheDocument()
  })
})

describe('패널 접힘 상태 저장', () => {
  it('ct.copilot.open에 저장하고 다시 그릴 때 복원한다', async () => {
    mockCopilotApi()
    seedSession({ orgRole: 'editor' })
    const user = userEvent.setup()
    const first = renderApp('/')
    await user.click(screen.getByRole('button', { name: '코파일럿 닫기' }))
    expect(localStorage.getItem('ct.copilot.open')).toBe('0')
    first.unmount()
    renderApp('/')
    expect(screen.getByRole('button', { name: '코파일럿 열기' })).toHaveAttribute('aria-expanded', 'false')
    await user.click(screen.getByRole('button', { name: '코파일럿 열기' }))
    expect(localStorage.getItem('ct.copilot.open')).toBe('1')
  })

  it('저장소를 못 써도 기본으로 열려 있다', () => {
    mockCopilotApi()
    seedSession({ orgRole: 'editor' })
    const spy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    renderApp('/')
    expect(screen.getByRole('button', { name: '코파일럿 닫기' })).toHaveAttribute('aria-expanded', 'true')
    spy.mockRestore()
  })
})
