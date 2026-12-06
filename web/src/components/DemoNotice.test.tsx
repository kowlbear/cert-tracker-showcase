import { screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockApi, renderApp, resetApiState } from '../test-utils'

const TEXT = '목업 데이터 · 데모 전용 · 실제 자료를 입력하지 마세요'

beforeEach(() => resetApiState())
afterEach(() => vi.unstubAllGlobals())

describe('DemoNotice 안내 띠', () => {
  it('demo_notice가 참이면 로그인 화면 위에 닫기 버튼 없이 보인다', async () => {
    mockApi({ 'GET /api/v1/auth/config': { body: { mode: 'dev', entra: null, demo_notice: true } } })
    renderApp('/login')
    const note = await screen.findByRole('note', { name: '데모 안내' })
    expect(note).toHaveTextContent(TEXT)
    expect(note.querySelector('button')).toBeNull()
  })

  it('거짓이거나 필드가 없으면 그리지 않는다', async () => {
    mockApi({ 'GET /api/v1/auth/config': { body: { mode: 'dev', entra: null, demo_notice: false } } })
    renderApp('/login')
    await screen.findByRole('heading', { level: 1 })
    await waitFor(() => expect(screen.queryByRole('note')).toBeNull())
  })

  it('설정 조회가 실패하면 그리지 않는다', async () => {
    mockApi({
      'GET /api/v1/auth/config': {
        status: 500,
        body: { code: 'x', message: '오류', request_id: 'r' },
      },
    })
    renderApp('/login')
    await waitFor(() => expect(screen.queryByText(TEXT)).toBeNull())
    expect(screen.queryByRole('note')).toBeNull()
  })
})
