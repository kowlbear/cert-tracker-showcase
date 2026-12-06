import { screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { memberMe, mockApi, renderApp, resetApiState, seedSession } from '../test-utils'
import { memberNameMap, replaceMemberTokens, UNKNOWN_MEMBER } from './members'

const ID1 = '00000000-0000-0000-0000-000000000001'
const ID2 = '00000000-0000-0000-0000-000000000002'

beforeEach(() => resetApiState())
afterEach(() => vi.unstubAllGlobals())

describe('{{member:UUID}} 치환', () => {
  const names = memberNameMap([
    { member_id: ID1, display_name: '가상 담당자', org_role: 'editor', status: 'active' },
  ])

  it('알려진 ID는 이름으로 바꾼다', () => {
    expect(replaceMemberTokens(`담당은 {{member:${ID1}}}입니다`, names)).toBe('담당은 가상 담당자입니다')
  })

  it('모르는 ID는 "알 수 없는 구성원"', () => {
    expect(replaceMemberTokens(`{{member:${ID2}}}`, names)).toBe(UNKNOWN_MEMBER)
  })

  it('여러 토큰과 대소문자 차이를 처리한다', () => {
    const upper = ID1.toUpperCase()
    expect(replaceMemberTokens(`{{member:${upper}}}, {{member:${ID2}}}`, names)).toBe(
      `가상 담당자, ${UNKNOWN_MEMBER}`,
    )
  })

  it('토큰이 아닌 글은 그대로 둔다', () => {
    expect(replaceMemberTokens('{{member:abc}} 그대로', names)).toBe('{{member:abc}} 그대로')
  })
})

describe('담당자 표시와 저장소', () => {
  it('기한 임박 표에서 담당자 ID를 /members 이름으로 보여 주고, 이름을 저장소에 남기지 않는다', async () => {
    seedSession({ orgRole: 'viewer' })
    mockApi({
      'GET /api/v1/me': { body: memberMe('viewer') },
      'GET /api/v1/members': {
        body: { items: [{ member_id: ID1, display_name: '가상 담당자', org_role: 'editor', status: 'active' }] },
      },
      'GET /api/v1/dashboard': {
        body: {
          today: '2026-12-10',
          deadline_window_days: 14,
          targets: [],
          due_soon: [
            { kind: 'task', id: 't1', title: '작업 하나', control_code: null, target_id: 'x', target_code: 'T-A', due_date: '2026-12-12', status: 'not_started', owner_member_id: ID1 },
            { kind: 'task', id: 't2', title: '작업 둘', control_code: null, target_id: 'x', target_code: 'T-A', due_date: '2026-12-13', status: 'not_started', owner_member_id: ID2 },
          ],
          pending_approval_count: 0,
          pending_exclusion_count: 0,
        },
      },
    })
    renderApp('/')
    expect(await screen.findByText('가상 담당자')).toBeInTheDocument()
    expect(screen.getByText(UNKNOWN_MEMBER)).toBeInTheDocument()
    const stored = JSON.stringify([sessionStorage.getItem('ct.session'), JSON.stringify(Object.entries(localStorage))])
    expect(stored).not.toContain('가상 담당자')
    expect(stored).not.toContain('테스터')
  })
})
