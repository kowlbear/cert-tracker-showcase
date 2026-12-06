import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockApi, renderApp, resetApiState } from './test-utils'

beforeEach(() => {
  resetApiState()
  mockApi({})
})
afterEach(() => vi.unstubAllGlobals())

describe('App 레이아웃', () => {
  it('본문 영역과 코파일럿 패널을 렌더한다', () => {
    renderApp('/login')
    expect(screen.getByRole('main', { name: '업무 화면' })).toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: '인증 코파일럿' })).toBeInTheDocument()
  })

  it('로그인하지 않았으면 로그인 화면으로 보낸다', async () => {
    renderApp('/')
    expect(await screen.findByRole('heading', { name: '개발용 로그인' })).toBeInTheDocument()
  })

  it('패널은 기본으로 열려 있다', () => {
    renderApp('/login')
    const toggle = screen.getByRole('button', { name: '코파일럿 닫기' })
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
  })

  it('토글 버튼으로 패널을 접고 다시 연다', async () => {
    const user = userEvent.setup()
    renderApp('/login')

    await user.click(screen.getByRole('button', { name: '코파일럿 닫기' }))
    const closed = screen.getByRole('button', { name: '코파일럿 열기' })
    expect(closed).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('heading', { name: '인증 코파일럿' })).not.toBeInTheDocument()

    await user.click(closed)
    expect(screen.getByRole('button', { name: '코파일럿 닫기' })).toHaveAttribute(
      'aria-expanded',
      'true',
    )
    expect(screen.getByRole('heading', { name: '인증 코파일럿' })).toBeInTheDocument()
  })
})
