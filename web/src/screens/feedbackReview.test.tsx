import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MEMBER_ID } from '../copilot-test-utils'
import { memberMe, mockApi, renderApp, resetApiState, seedSession } from '../test-utils'

beforeEach(() => resetApiState())
afterEach(() => vi.unstubAllGlobals())

const list = {
  days: 7,
  total: 2,
  up_count: 1,
  down_count: 1,
  items: [
    {
      feedback_id: 'f1',
      message_id: 'm1',
      rating: 'down',
      reason: '근거가 부족',
      member_id: MEMBER_ID,
      created_at: '2026-12-09T01:02:03Z',
      request_id: 'r1',
      scenario: 'S2',
      answer_source: 'model_annotated',
      question: `질문 {{member:${MEMBER_ID}}}`,
      answer: `답변 담당 {{member:${MEMBER_ID}}}`,
    },
    {
      feedback_id: 'f2',
      message_id: 'm2',
      rating: 'up',
      reason: null,
      member_id: null,
      created_at: '2026-12-08T01:02:03Z',
      request_id: 'r2',
      scenario: 'S1',
      answer_source: 'model',
      question: '현황',
      answer: '38.3%',
    },
  ],
}

function setup(role: 'admin' | 'editor') {
  seedSession({ orgRole: role })
  return mockApi({
    'GET /api/v1/me': { body: memberMe(role) },
    'GET /api/v1/members': {
      body: { items: [{ member_id: MEMBER_ID, display_name: '가상 담당자', email: 'a@example.invalid', org_role: 'admin' }] },
    },
    'GET /api/v1/copilot/feedback': { body: list },
  })
}

describe('피드백 검토 화면', () => {
  it('admin은 메뉴와 목록을 보고 토큰이 이름으로 바뀐다', async () => {
    const api = setup('admin')
    renderApp('/copilot/feedback')
    expect(await screen.findByRole('heading', { name: '코파일럿 피드백 검토' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '코파일럿 피드백' })).toBeInTheDocument()
    expect(await screen.findByText(/좋아요 1건 · 싫어요 1건/)).toBeInTheDocument()
    expect(screen.getByText(/근거가 부족/)).toBeInTheDocument()
    expect(screen.getByText(/답변 담당 가상 담당자/)).toBeInTheDocument()
    expect(screen.queryByText(/\{\{member/)).not.toBeInTheDocument()
    expect(api.calls.find((c) => c.path.startsWith('/api/v1/copilot/feedback'))!.path).toBe(
      '/api/v1/copilot/feedback?days=7&limit=50&offset=0',
    )
  })

  it('기간·평가 필터가 쿼리로 간다', async () => {
    const api = setup('admin')
    const user = userEvent.setup()
    renderApp('/copilot/feedback')
    await screen.findByText(/좋아요 1건/)
    await user.selectOptions(screen.getByLabelText('평가'), 'down')
    await user.selectOptions(screen.getByLabelText('기간'), '30')
    await waitFor(() =>
      expect(api.calls.some((c) => c.path === '/api/v1/copilot/feedback?days=30&rating=down&limit=50&offset=0')).toBe(true),
    )
  })

  it('admin이 아니면 메뉴가 없고 접근하면 대시보드로 보낸다', async () => {
    const api = setup('editor')
    renderApp('/copilot/feedback')
    await waitFor(() => expect(screen.queryByRole('heading', { name: '코파일럿 피드백 검토' })).not.toBeInTheDocument())
    expect(screen.queryByRole('link', { name: '코파일럿 피드백' })).not.toBeInTheDocument()
    expect(api.calls.some((c) => c.path.startsWith('/api/v1/copilot/feedback'))).toBe(false)
  })
})
