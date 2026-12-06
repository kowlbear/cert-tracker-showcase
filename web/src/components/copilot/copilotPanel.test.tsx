import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { AppProviders } from '../../App'
import { memberMe, resetApiState, seedSession } from '../../test-utils'
import { AI_NOTICE, CopilotPanel } from './CopilotPanel'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MEMBER_ID, mockCopilotApi, renderPanel, sseFrame } from '../../copilot-test-utils'


beforeEach(() => resetApiState())
afterEach(() => vi.unstubAllGlobals())

const agent = (name: string, step: string) => sseFrame('agent', { name, step, scenario: 'S1', request_id: 'r' })
const token = (text: string) => sseFrame('token', { text, request_id: 'r' })
const done = (extra: Record<string, unknown> = {}) =>
  sseFrame('done', { message_id: 'm-1', scenario: 'S1', citation_count: 0, coverage: { requested: 3, failed: [] }, request_id: 'r', ...extra })

async function ask(user: ReturnType<typeof userEvent.setup>, text: string) {
  await user.type(screen.getByRole('textbox', { name: '코파일럿에 질문' }), text)
  await user.keyboard('{Enter}')
}

describe('빠른 질문·문맥·고지', () => {
  it('빠른 질문 4개와 상시 고지, 첨부 문맥을 보여 준다', () => {
    mockCopilotApi()
    renderPanel('/targets/T-IS2000-SL2/controls/CR%201.7')
    const group = screen.getByRole('group', { name: '빠른 질문' })
    expect(within(group).getAllByRole('button')).toHaveLength(4)
    expect(screen.getByText(AI_NOTICE)).toBeInTheDocument()
    expect(screen.getByTestId('copilot-context')).toHaveTextContent(
      '요구사항 · 목표 T-IS2000-SL2 · 요구사항 CR 1.7',
    )
  })

  it('빠른 질문을 누르면 문맥이 들어간 질문과 view가 요청 본문에 실린다', async () => {
    const api = mockCopilotApi()
    api.nextStream()
    const user = userEvent.setup()
    renderPanel('/targets/T-IS2000-SL2')
    await user.click(screen.getByRole('button', { name: '현황 요약' }))
    await waitFor(() => expect(api.calls.some((c) => c.path.endsWith('/messages'))).toBe(true))
    const msg = api.calls.find((c) => c.path.endsWith('/messages'))!
    expect(msg.path).toBe('/api/v1/copilot/sessions/sess-1/messages')
    expect(msg.body).toEqual({
      question: 'T-IS2000-SL2 인증 진행 상황 요약해줘',
      view: { page: 'target_detail', target_code: 'T-IS2000-SL2' },
    })
  })

  it('요구사항 화면이 아니면 "이 요구사항 설명"은 쓸 수 없다', () => {
    mockCopilotApi()
    renderPanel('/')
    expect(screen.getByRole('button', { name: '이 요구사항 설명' })).toBeDisabled()
  })
})

describe('스트리밍 렌더링', () => {
  it('단계 표시 순서, 토큰 누적, 근거 칩, done 뒤 피드백 버튼', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/targets/T-SDLA')
    await ask(user, '요약해줘')
    await waitFor(() => expect(s.s).not.toBeNull())

    act(() => s.s!.push(agent('router', 'start')))
    expect(await screen.findByRole('status')).toHaveTextContent('질문 분석 중')
    act(() => s.s!.push(agent('router', 'end') + agent('gather', 'start')))
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('데이터 조회 중'))
    expect(screen.getByText('질문 분석 완료')).toBeInTheDocument()
    act(() => s.s!.push(agent('gather', 'end') + agent('s1_briefing', 'start')))
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('답변 작성(현황 브리핑) 중'))

    act(() => s.s!.push(token('진척 ') + token('38.3%')))
    expect(await screen.findByText('진척 38.3%')).toBeInTheDocument()
    // 스트리밍 중에는 읽기 도구가 토큰마다 읽지 않게 busy
    expect(screen.getByLabelText('대화')).toHaveAttribute('aria-busy', 'true')
    expect(screen.queryByRole('button', { name: '좋아요' })).not.toBeInTheDocument()

    act(() =>
      s.s!.push(
        sseFrame('citation', { type: 'target', id: 'T-SDLA', title: 'SDLA', request_id: 'r' }) +
          sseFrame('citation', { type: 'evidence', id: 'EV-0006 v2', title: '개발 절차서', request_id: 'r' }) +
          done({ citation_count: 2 }),
      ),
    )
    const chips = await screen.findByRole('list', { name: '근거' })
    const links = within(chips).getAllByRole('link')
    expect(links[0]).toHaveAttribute('href', '/targets/T-SDLA')
    expect(links[1]).toHaveAttribute('href', '/evidence/EV-0006')
    expect(screen.getByRole('button', { name: '좋아요' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '싫어요' })).toBeInTheDocument()
    expect(screen.getByLabelText('대화')).toHaveAttribute('aria-busy', 'false')
  })

  it('retry를 받으면 답변과 근거를 지우고 "다시 확인하는 중"을 보이며 이어서 채운다', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, '질문')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() =>
      s.s!.push(
        token('초안 답변') + sseFrame('citation', { type: 'target', id: 'T-A', title: '초안 근거', request_id: 'r' }),
      ),
    )
    expect(await screen.findByText('초안 답변')).toBeInTheDocument()
    expect(screen.getByText(/초안 근거/)).toBeInTheDocument()

    act(() => s.s!.push(agent('critic', 'retry')))
    await waitFor(() => expect(screen.queryByText('초안 답변')).not.toBeInTheDocument())
    expect(screen.queryByText(/초안 근거/)).not.toBeInTheDocument()
    expect(screen.getByText(/답변을 다시 확인하는 중/)).toBeInTheDocument()

    act(() => s.s!.push(token('재작성 답변') + done({ annotated: true, answer_source: 'model_annotated' })))
    expect(await screen.findByText('재작성 답변')).toBeInTheDocument()
    expect(screen.queryByText(/다시 확인하는 중/)).not.toBeInTheDocument()
    expect(screen.getByText('(확인 필요)')).toBeInTheDocument()
  })

  it('커버리지 실패가 있으면 구조화된 안내를 보인다', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, '질문')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() => s.s!.push(token('답') + done({ coverage: { requested: 3, failed: ['list_deadlines'] } })))
    expect(await screen.findByText('일부 정보를 불러오지 못했습니다')).toBeInTheDocument()
    expect(screen.getByText('기한')).toBeInTheDocument()
  })

  it('답변은 텍스트로만 그리고 {{member}} 토큰은 화면에서 이름으로 바꾼다', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    const { container } = renderPanel('/')
    await ask(user, '질문')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() =>
      s.s!.push(
        token(`담당 {{member:${MEMBER_ID}}} <b>굵게</b> **마크다운**\n둘째 줄 `) +
          token('https://example.invalid/x') +
          done(),
      ),
    )
    await screen.findByText(/가상 담당자/)
    const ans = container.querySelector('.answer')!
    expect(ans.textContent).toContain('담당 가상 담당자 <b>굵게</b> 마크다운')
    expect(ans.querySelector('strong')?.textContent).toBe('마크다운')
    expect(ans.innerHTML).not.toContain('<b>')
    expect(ans.querySelector('a')).toBeNull()
    expect(ans.textContent).not.toContain('{{member')
  })

  it('error 이벤트는 코드별 안내와 [다시 시도]를 보이고, 다시 시도하면 같은 질문을 보낸다', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, '다시 물을 질문')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() =>
      s.s!.push(sseFrame('error', { code: 'LLM_UNAVAILABLE', message: 'x', retryable: true, request_id: 'r' })),
    )
    expect(await screen.findByRole('alert')).toHaveTextContent('AI 모델을 잠시 사용할 수 없습니다.')
    expect(screen.queryByRole('button', { name: '좋아요' })).not.toBeInTheDocument()

    const s2 = api.nextStream()
    await user.click(screen.getByRole('button', { name: '다시 시도' }))
    await waitFor(() => expect(s2.s).not.toBeNull())
    const bodies = api.calls.filter((c) => c.path.endsWith('/messages')).map((c) => c.body)
    expect(bodies).toHaveLength(2)
    expect((bodies[1] as { question: string }).question).toBe('다시 물을 질문')
    // 세션은 한 번만 만든다
    expect(api.calls.filter((c) => c.path === '/api/v1/copilot/sessions')).toHaveLength(1)
  })

  it('retryable이 아닌 오류에는 [다시 시도]가 없다', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, 'q')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() => s.s!.push(sseFrame('error', { code: 'INTERNAL', message: 'x', retryable: false, request_id: 'r' })))
    await screen.findByRole('alert')
    expect(screen.queryByRole('button', { name: '다시 시도' })).not.toBeInTheDocument()
  })

  it('done·error 없이 스트림이 끊기면 "연결이 끊겼습니다"', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, 'q')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() => {
      s.s!.push(token('부분'))
      s.s!.close()
    })
    expect(await screen.findByRole('alert')).toHaveTextContent('연결이 끊겼습니다')
    expect(screen.getByRole('button', { name: '다시 시도' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '좋아요' })).not.toBeInTheDocument()
  })

  it('[중지]는 요청을 abort하고 중지 표시를 남긴다', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, 'q')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() => s.s!.push(token('진행')))
    await screen.findByText('진행')
    const call = api.calls.find((c) => c.path.endsWith('/messages'))!
    expect(call.signal?.aborted).toBe(false)
    await user.click(screen.getByRole('button', { name: '중지' }))
    expect(call.signal?.aborted).toBe(true)
    expect(await screen.findByText('답변을 중지했습니다.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '좋아요' })).not.toBeInTheDocument()
  })

  it('패널을 닫으면 진행 중인 스트림을 끊는다', async () => {
    const api = mockCopilotApi()
    const s = api.nextStream()
    const user = userEvent.setup()
    const { rerender } = renderPanelWithRerender()
    await ask(user, 'q')
    await waitFor(() => expect(s.s).not.toBeNull())
    const call = api.calls.find((c) => c.path.endsWith('/messages'))!
    expect(call.signal?.aborted).toBe(false)
    rerender(false)
    expect(call.signal?.aborted).toBe(true)
  })

  it('Shift+Enter는 줄바꿈, 한 번에 하나의 질문만', async () => {
    const api = mockCopilotApi()
    api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    const box = screen.getByRole('textbox', { name: '코파일럿에 질문' })
    await user.type(box, '첫줄{Shift>}{Enter}{/Shift}둘째줄')
    expect(box).toHaveValue('첫줄\n둘째줄')
    await user.keyboard('{Enter}')
    await waitFor(() => expect(api.calls.some((c) => c.path.endsWith('/messages'))).toBe(true))
    expect((api.calls.find((c) => c.path.endsWith('/messages'))!.body as { question: string }).question).toBe('첫줄\n둘째줄')
    expect(screen.getByRole('button', { name: '보내기' })).toBeDisabled()
  })
})

describe('제안 확인 카드', () => {
  const proposalFrame = sseFrame('proposal', {
    proposal_id: 'p-1',
    kind: 'task',
    summary: { target_code: 'T-IS2000-SL2', control_code: 'CR 1.7' },
    status: 'pending',
    expires_at: '2026-12-11T00:00:00Z',
    notice: '확인 후 반영',
    request_id: 'r',
  })
  const detail = {
    proposal_id: 'p-1',
    kind: 'task',
    status: 'pending',
    target_code: 'T-IS2000-SL2',
    control_code: 'CR 1.7',
    summary: { target_code: 'T-IS2000-SL2', control_code: 'CR 1.7', title: '비밀번호 정책 검증 테스트', due_date: '2026-12-20' },
  }

  async function withCard(handlers: Parameters<typeof mockCopilotApi>[0], role: 'editor' | 'viewer' = 'editor') {
    const api = mockCopilotApi({
      'GET /api/v1/me': { body: memberMe(role) },
      'GET /api/v1/copilot/proposals/p-1': { body: detail },
      ...handlers,
    })
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/', role)
    await ask(user, 'CR 1.7 작업 하나 만들어줘')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() => s.s!.push(token('제안합니다') + proposalFrame + done()))
    await screen.findByRole('region', { name: '작업 만들기 제안' })
    return { api, user }
  }

  it('카드에 요약·확인 전 문구를 보이고 [확인]은 accept를 보낸 뒤 결과 링크를 준다', async () => {
    const { api, user } = await withCard({
      'POST /api/v1/copilot/proposals/p-1/decision': {
        body: { ...detail, status: 'accepted', result_id: 'task-1', result_type: 'task' },
      },
    })
    expect(await screen.findByText('비밀번호 정책 검증 테스트')).toBeInTheDocument()
    expect(screen.getByText(/확인을 누르면 반영됩니다/)).toBeInTheDocument()
    // 확인 전에는 결정 요청이 없다
    expect(api.calls.some((c) => c.path.endsWith('/decision'))).toBe(false)
    await user.click(screen.getByRole('button', { name: '확인' }))
    const call = api.calls.find((c) => c.path.endsWith('/decision'))!
    expect(call.body).toEqual({ decision: 'accept' })
    expect(await screen.findByText(/반영되었습니다/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '결과 보기' })).toHaveAttribute(
      'href',
      '/targets/T-IS2000-SL2/controls/CR%201.7',
    )
  })

  it('[취소]는 reject를 보낸다', async () => {
    const { api, user } = await withCard({
      'POST /api/v1/copilot/proposals/p-1/decision': { body: { ...detail, status: 'rejected' } },
    })
    await user.click(screen.getByRole('button', { name: '취소' }))
    expect(api.calls.find((c) => c.path.endsWith('/decision'))!.body).toEqual({ decision: 'reject' })
    expect(await screen.findByText(/제안을 취소했습니다/)).toBeInTheDocument()
  })

  it.each([
    [409, 'proposal_already_decided', '이미 처리된 제안입니다.'],
    [409, 'already_linked', '이미 연결되어 있어 반영하지 않았습니다.'],
    [410, 'proposal_expired', '제안이 만료되어 반영하지 않았습니다.'],
    [422, 'invalid_proposal', '제안 내용이 올바르지 않아 반영하지 않았습니다.'],
    [403, 'forbidden', '이 제안을 확인할 권한이 없습니다.'],
  ])('오류 %s %s는 한국어로 안내한다', async (status, code, text) => {
    const { user } = await withCard({
      'POST /api/v1/copilot/proposals/p-1/decision': { status, body: { code, message: 'x', request_id: 'r' } },
    })
    await user.click(screen.getByRole('button', { name: '확인' }))
    expect(await screen.findByText(text)).toBeInTheDocument()
  })

  it('viewer에게는 버튼이 비활성이다', async () => {
    await withCard({}, 'viewer')
    expect(screen.getByRole('button', { name: '확인' })).toBeDisabled()
    expect(screen.getByRole('button', { name: '취소' })).toBeDisabled()
  })

  it('패널을 닫았다 다시 열면 세션의 대기 중 제안을 복원한다', async () => {
    const api = mockCopilotApi({
      'GET /api/v1/copilot/sessions/sess-1/proposals': {
        body: { items: [{ ...detail, expires_at: '2026-12-11T00:00:00Z' }] },
      },
      'GET /api/v1/copilot/proposals/p-1': { body: detail },
    })
    const s = api.nextStream()
    const user = userEvent.setup()
    // 먼저 질문으로 세션을 만든다(제안 이벤트 없이 끝)
    const { rerender } = renderPanelWithRerender()
    await ask(user, 'q')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() => s.s!.push(token('답') + done()))
    await screen.findByText('답')
    expect(screen.queryByRole('region', { name: '작업 만들기 제안' })).not.toBeInTheDocument()
    rerender(false)
    rerender(true)
    expect(await screen.findByRole('region', { name: '작업 만들기 제안' })).toBeInTheDocument()
    expect(screen.getByText('확인을 기다리는 제안')).toBeInTheDocument()
  })
})

describe('피드백', () => {
  async function answered() {
    const api = mockCopilotApi({
      'POST /api/v1/copilot/messages/m-1/feedback': { body: { feedback_id: 'f', rating: 'up', reason: null, updated: false } },
    })
    const s = api.nextStream()
    const user = userEvent.setup()
    renderPanel('/')
    await ask(user, 'q')
    await waitFor(() => expect(s.s).not.toBeNull())
    act(() => s.s!.push(token('답') + done()))
    await screen.findByRole('button', { name: '좋아요' })
    return { api, user }
  }

  it('좋아요는 rating만, 보낸 상태를 표시한다', async () => {
    const { api, user } = await answered()
    await user.click(screen.getByRole('button', { name: '좋아요' }))
    const call = api.calls.find((c) => c.path.endsWith('/feedback'))!
    expect(call.path).toBe('/api/v1/copilot/messages/m-1/feedback')
    expect(call.body).toEqual({ rating: 'up' })
    expect(await screen.findByText(/평가를 보냈습니다\(좋아요\)/)).toBeInTheDocument()
  })

  it('싫어요는 사유(선택)를 받고 500자로 제한하며, 다시 보내면 갱신 요청을 보낸다', async () => {
    const { api, user } = await answered()
    await user.click(screen.getByRole('button', { name: '싫어요' }))
    const box = screen.getByRole('textbox', { name: /사유/ })
    expect(box).toHaveAttribute('maxlength', '500')
    await user.type(box, '근거가 부족함')
    expect(screen.getByText('7/500')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '싫어요 보내기' }))
    await waitFor(() => expect(api.calls.filter((c) => c.path.endsWith('/feedback'))).toHaveLength(1))
    expect(api.calls.find((c) => c.path.endsWith('/feedback'))!.body).toEqual({ rating: 'down', reason: '근거가 부족함' })
    // 다시 좋아요 → 갱신
    await user.click(screen.getByRole('button', { name: '좋아요' }))
    await waitFor(() => expect(api.calls.filter((c) => c.path.endsWith('/feedback'))).toHaveLength(2))
  })
})

// open 값을 바꿔 다시 그리는 도우미(패널 접기·펼치기)

function renderPanelWithRerender() {
  seedSession({ orgRole: 'editor' })
  const make = (open: boolean) => (
    <MemoryRouter>
      <AppProviders>
        <CopilotPanel open={open} />
      </AppProviders>
    </MemoryRouter>
  )
  const r = render(make(true))
  return { rerender: (open: boolean) => r.rerender(make(open)) }
}
