import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { neutralizeCell, parseCsv, replaceMemberColumns } from '../lib/csv'
import { memberMe, mockApi, renderApp, resetApiState, seedSession } from '../test-utils'

const saved: { blob: Blob; name: string }[] = []
vi.mock('../lib/csv', async (orig) => {
  const real = await orig<typeof import('../lib/csv')>()
  return { ...real, saveBlob: (blob: Blob, name: string) => void saved.push({ blob, name }) }
})

beforeEach(() => {
  resetApiState()
  saved.length = 0
})
afterEach(() => vi.unstubAllGlobals())

const M1 = '00000000-0000-0000-0000-0000000000a1'
const M2 = '00000000-0000-0000-0000-0000000000a2'
const MEMBERS = {
  items: [
    { member_id: M1, display_name: '가상 작성자', org_role: 'editor', status: 'active' },
    { member_id: M2, display_name: '=가상 승인자', org_role: 'admin', status: 'active' },
  ],
}

function base(role: 'admin' | 'editor' | 'viewer') {
  seedSession({ orgRole: role })
  return {
    'GET /api/v1/me': { body: memberMe(role) },
    'GET /api/v1/members': { body: MEMBERS },
  }
}

const event = (id: number) => ({
  id, at: '2026-12-10T01:02:03+00:00', actor_kind: 'member', actor_member_id: M1, action: 'evidence.submitted', object_type: 'evidence',
  object_id: 'ev-1', object_code: 'EV-0001', object_version: 1, payload: { stage: 'submit' }, hash_prev: null, hash: 'h',
})

const VERIFY = { valid: true, total: 7, linked: 7, bad: 0, unlinked: 0, heads: 1, forks: 0, first_bad_id: null, bad_ids: [], timezone: 'UTC', verified_at: '2026-12-10T03:00:00+00:00' }

describe('CSV 유틸', () => {
  it('member_id 열만 이름으로 바꾸고 수식 시작 이름에는 작은따옴표를 붙인다', () => {
    const csv = `${String.fromCharCode(0xfeff)}id,actor_member_id,payload_json\r\n1,${M1},"{""a"":1,""b"":""x,y""}"\r\n2,${M2},z\r\n3,00000000-0000-0000-0000-0000000000ff,w\r\n`
    const out = replaceMemberColumns(csv, new Map([[M1, '가상 작성자'], [M2, '=가상 승인자']]))
    const rows = parseCsv(out)
    expect(rows[1][1]).toBe('가상 작성자')
    expect(rows[2][1]).toBe("'=가상 승인자")
    expect(rows[3][1]).toBe('00000000-0000-0000-0000-0000000000ff') // 모르는 ID는 그대로
    expect(rows[1][2]).toBe('{"a":1,"b":"x,y"}') // 따옴표·쉼표 보존
    expect(out.charCodeAt(0)).toBe(0xfeff)
  })

  it('수식 시작 문자를 방어한다', () => {
    for (const v of ['=1+1', '+1', '-1', '@x', '\tx']) expect(neutralizeCell(v)).toBe(`'${v}`)
    expect(neutralizeCell('안녕')).toBe('안녕')
  })
})

describe('감사 로그', () => {
  it('admin이 아니면 서버가 거부하고(403) 오류를 보인다', async () => {
    mockApi({
      ...base('editor'),
      'GET /api/v1/audit': { status: 403, body: { code: 'forbidden', message: '권한이 없습니다', request_id: 'r-403' } },
    })
    renderApp('/audit')
    expect(await screen.findByRole('alert')).toHaveTextContent('권한이 없습니다')
  })

  it('필터를 쿼리로 보내고 페이지를 넘긴다', async () => {
    const user = userEvent.setup()
    const page1 = Array.from({ length: 50 }, (_, i) => event(i + 1))
    const { calls } = mockApi({
      ...base('admin'),
      'GET /api/v1/audit': ({ url }) => ({ body: { items: url.includes('offset=50') ? [event(51)] : page1, limit: 50, offset: 0 } }),
    })
    renderApp('/audit')
    expect(await screen.findAllByText('evidence.submitted')).toHaveLength(50)
    await user.type(screen.getByLabelText('대상 ID 또는 증적 코드'), 'EV-0001')
    await user.type(screen.getByLabelText('행위'), 'evidence.')
    await user.click(screen.getByRole('button', { name: '조회' }))
    await waitFor(() => expect(calls.some((c) => c.path.includes('object_id=EV-0001'))).toBe(true))
    const q = new URLSearchParams(calls.filter((c) => c.path.startsWith('/api/v1/audit?')).at(-1)!.path.split('?')[1])
    expect(q.get('action')).toBe('evidence.')
    expect(q.get('limit')).toBe('50')
    await user.click(await screen.findByRole('button', { name: '다음 페이지' }))
    await waitFor(() => expect(calls.some((c) => c.path.includes('offset=50'))).toBe(true))
    expect(await screen.findAllByText('evidence.submitted')).toHaveLength(1)
  })

  it('체인 검증 결과를 서버 값 그대로 보인다(valid)', async () => {
    const user = userEvent.setup()
    mockApi({ ...base('admin'), 'GET /api/v1/audit': { body: { items: [], limit: 50, offset: 0 } }, 'GET /api/v1/audit/verify': { body: VERIFY } })
    renderApp('/audit')
    await user.click(await screen.findByRole('button', { name: '체인 검증 실행' }))
    const box = await screen.findByRole('status', { name: '체인 검증 결과' })
    expect(box).toHaveTextContent('체인이 유효합니다(valid)')
    expect(box).toHaveTextContent(/전체 이벤트 수\(total\)7/)
    expect(box).toHaveTextContent(/시작점 수\(heads\)1/)
    expect(box).toHaveTextContent(/분기 수\(forks\)0/)
  })

  it('체인 검증 실패(invalid)와 bad·unlinked 수를 보인다', async () => {
    const user = userEvent.setup()
    mockApi({
      ...base('admin'),
      'GET /api/v1/audit': { body: { items: [], limit: 50, offset: 0 } },
      'GET /api/v1/audit/verify': { body: { ...VERIFY, valid: false, bad: 2, unlinked: 3, linked: 4, first_bad_id: 5, bad_ids: [5, 6] } },
    })
    renderApp('/audit')
    await user.click(await screen.findByRole('button', { name: '체인 검증 실행' }))
    const box = await screen.findByRole('status', { name: '체인 검증 결과' })
    expect(box).toHaveTextContent('체인에 문제가 있습니다(invalid)')
    expect(box).toHaveTextContent(/해시 불일치\(bad\)2/)
    expect(box).toHaveTextContent(/끊긴 이벤트\(unlinked\)3/)
    expect(box).toHaveTextContent(/첫 불일치 번호5/)
  })

  it('CSV 원본은 서버 본문 그대로, 이름 치환본은 member_id 열만 바꿔 저장한다', async () => {
    const user = userEvent.setup()
    const serverCsv = `id,actor_member_id\r\n1,${M1}\r\n2,${M2}\r\n`
    base('admin')
    const calls: { method: string; path: string; init: RequestInit }[] = []
    // mockApi는 본문을 JSON으로 만들므로 CSV(text) 응답은 직접 만든 fetch로 대체한다
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init: RequestInit = {}) => {
        const url = String(input)
        calls.push({ method: (init.method ?? 'GET').toUpperCase(), path: url, init })
        if (url.startsWith('/api/v1/audit/export')) return Promise.resolve(new Response(serverCsv, { headers: { 'Content-Type': 'text/csv' } }))
        const body = url.startsWith('/api/v1/members') ? MEMBERS : url.startsWith('/api/v1/me') ? memberMe('admin') :{ items: [], limit: 50, offset: 0 }
        return Promise.resolve(new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } }))
      }),
    )
    renderApp('/audit')
    await user.click(await screen.findByRole('button', { name: 'CSV 내보내기(원본, member_id)' }))
    await waitFor(() => expect(saved).toHaveLength(1))
    expect(await saved[0].blob.text()).toBe(serverCsv)
    expect(saved[0].name).toBe('audit.csv')
    const named = await screen.findByRole('button', { name: 'CSV 내보내기(이름으로 치환)' })
    await waitFor(() => expect(named).toBeEnabled())
    await user.click(named)
    await waitFor(() => expect(saved).toHaveLength(2))
    const text = await saved[1].blob.text()
    expect(saved[1].name).toBe('audit-names.csv')
    expect(text).toContain('가상 작성자')
    expect(text).toContain("'=가상 승인자")
    expect(text).not.toContain(M1)
  })
})

describe('승인 이력 CSV 내보내기', () => {
  it('결정 필터를 내보내기에도 넘기고, 두 사람 열을 치환하며 칸 안의 줄바꿈·따옴표를 보존한다', async () => {
    const user = userEvent.setup()
    base('viewer')
    const comment = '첫 줄 "인용"\n둘째 줄, 쉼표'
    const serverCsv = `evidence_code,actor_member_id,uploaded_by,comment\r\nEV-0001,${M1},${M2},"${comment.replace(/"/g, '""')}"\r\n`
    const calls: string[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input)
        calls.push(url)
        if (url.startsWith('/api/v1/audit/approvals/export'))
          return Promise.resolve(new Response(serverCsv, { headers: { 'Content-Type': 'text/csv' } }))
        const body = url.startsWith('/api/v1/members') ? MEMBERS : url.startsWith('/api/v1/me') ? memberMe('viewer') : { items: [], limit: 1000, offset: 0 }
        return Promise.resolve(new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } }))
      }),
    )
    renderApp('/audit/approvals')
    await user.selectOptions(await screen.findByLabelText('결정'), 'approved')
    const named = await screen.findByRole('button', { name: 'CSV 내보내기(이름으로 치환)' })
    await waitFor(() => expect(named).toBeEnabled())
    await user.click(named)
    await waitFor(() => expect(saved).toHaveLength(1))
    expect(calls).toContain('/api/v1/audit/approvals/export?decision=approved')
    expect(saved[0].name).toBe('approval-history-names.csv')
    const rows = parseCsv(await saved[0].blob.text())
    expect(rows[1]).toEqual(['EV-0001', '가상 작성자', "'=가상 승인자", comment])
  })
})

describe('승인 이력', () => {
  it('viewer도 보고, 누가·언제·어떤 버전을 처리했는지 이름으로 보인다', async () => {
    mockApi({
      ...base('viewer'),
      'GET /api/v1/audit/approvals': {
        body: { items: [{ evidence_id: 'ev-1', evidence_code: 'EV-0001', version: 2, version_id: 'ver-2', stage: 'approve', decision: 'approved', actor_member_id: M1, uploaded_by: M2, comment: null, at: '2026-12-10T02:00:00+00:00' }], limit: 1000, offset: 0 },
      },
    })
    renderApp('/audit/approvals')
    const row = (await screen.findByRole('link', { name: 'EV-0001' })).closest('tr')!
    expect(row).toHaveTextContent('v2')
    expect(row).toHaveTextContent('승인')
    expect(row).toHaveTextContent('가상 작성자')
    expect(row).toHaveTextContent('2026-12-10 02:00:00')
  })
})
