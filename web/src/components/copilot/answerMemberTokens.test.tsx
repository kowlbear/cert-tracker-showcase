import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MEMBER_ID, mockCopilotApi, renderPanel, sseFrame } from '../../copilot-test-utils'
import { resetApiState } from '../../test-utils'

beforeEach(() => resetApiState())
afterEach(() => vi.unstubAllGlobals())

const token = (text: string) => sseFrame('token', { text, request_id: 'r' })
const done = () =>
  sseFrame('done', { message_id: 'm-1', scenario: 'S1', citation_count: 0, coverage: { requested: 1, failed: [] }, request_id: 'r' })
const TOK = `{{member:${MEMBER_ID}}}`

async function answer(text: string, displayName = '가상 담당자') {
  const api = mockCopilotApi({
    'GET /api/v1/members': {
      body: { items: [{ member_id: MEMBER_ID, display_name: displayName, email: 'a@example.invalid', org_role: 'editor' }] },
    },
  })
  const s = api.nextStream()
  const user = userEvent.setup()
  const { container } = renderPanel('/')
  await user.type(screen.getByRole('textbox', { name: '코파일럿에 질문' }), '질문')
  await user.keyboard('{Enter}')
  await waitFor(() => expect(s.s).not.toBeNull())
  act(() => s.s!.push(token(text) + done()))
  await waitFor(() => expect(container.querySelector('.answer')).not.toBeNull())
  // 구성원 목록이 로드돼 토큰이 이름으로 바뀔 때까지 기다린다
  await waitFor(() => expect(container.querySelector('.answer')!.textContent).not.toContain('{{member'))
  return container.querySelector('.answer')!
}

describe('렌더러의 {{member:UUID}} 치환', () => {
  it('소제목·목록·굵게 안에서 이름으로 바뀐다', async () => {
    const ans = await answer(`### 담당 ${TOK}\n\n- 첫째 ${TOK}\n\n**굵게 ${TOK}** 끝`)
    expect(ans.querySelector('.answer__h strong')?.textContent).toBe('담당 가상 담당자')
    expect(ans.querySelector('li')?.textContent).toBe('첫째 가상 담당자')
    expect(ans.querySelector('p:not(.answer__h) strong')?.textContent).toBe('굵게 가상 담당자')
    expect(ans.textContent).not.toContain('{{member')
  })

  it('** 에 붙어 있어도 토큰이 이름으로 바뀐다', async () => {
    const ans = await answer(`**${TOK}**님과 ${TOK}**`)
    expect(ans.querySelector('strong')?.textContent).toBe('가상 담당자')
    expect(ans.textContent).toContain('님과 가상 담당자**')
  })

  it('이름에 *·`이 있어도 다시 마크다운으로 해석되지 않는다', async () => {
    const ans = await answer(`담당 ${TOK} 와 ${TOK}`, '**김*보안** `x`')
    expect(ans.querySelector('strong')).toBeNull()
    expect(ans.querySelector('code')).toBeNull()
    expect(ans.textContent).toContain('담당 **김*보안** `x` 와 **김*보안** `x`')
  })
})
