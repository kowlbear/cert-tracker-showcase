import { render, screen } from '@testing-library/react'
import { MemoryRouter, useNavigate } from 'react-router'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { viewFromPath } from './routes'
import { ScreenContextProvider, useScreenExtra, useScreenView } from './screenContext'

describe('viewFromPath', () => {
  it.each([
    ['/', { page: 'dashboard' }],
    ['/products', { page: 'product_list' }],
    ['/products/IS-2000', { page: 'product', product_code: 'IS-2000' }],
    ['/targets/new', { page: 'target_new' }],
    ['/targets/T-IS2000-SL2', { page: 'target_detail', target_code: 'T-IS2000-SL2' }],
    [
      '/targets/T-IS2000-SL2/controls/SVV-3',
      { page: 'control_detail', target_code: 'T-IS2000-SL2', control_code: 'SVV-3' },
    ],
    ['/controls/CR%201.1', { page: 'control_detail', control_code: 'CR 1.1' }],
    ['/catalog', { page: 'catalog' }],
    ['/evidence', { page: 'evidence_list' }],
    ['/evidence/EV-0008', { page: 'evidence_detail' }],
    ['/audit', { page: 'audit' }],
    ['/audit/approvals', { page: 'approvals' }],
  ])('%s', (path, expected) => {
    expect(viewFromPath(path)).toEqual(expected)
  })
})

function Probe() {
  const navigate = useNavigate()
  const view = useScreenView()
  return (
    <>
      <output aria-label="view">{JSON.stringify(view)}</output>
      <button type="button" onClick={() => void navigate('/targets/T-SDLA')}>
        목표로
      </button>
      <button type="button" onClick={() => void navigate('/targets/T-SDLA/controls/SM-1')}>
        요구사항으로
      </button>
    </>
  )
}

function WithExtra() {
  useScreenExtra({ product_code: 'IS-2000' })
  return null
}

describe('화면 문맥 전역 상태', () => {
  it('화면 이동 시 문맥이 갱신된다', async () => {
    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/']}>
        <ScreenContextProvider>
          <Probe />
        </ScreenContextProvider>
      </MemoryRouter>,
    )
    expect(screen.getByLabelText('view')).toHaveTextContent('"page":"dashboard"')
    await user.click(screen.getByRole('button', { name: '목표로' }))
    expect(JSON.parse(screen.getByLabelText('view').textContent ?? '')).toEqual({
      page: 'target_detail',
      target_code: 'T-SDLA',
    })
    await user.click(screen.getByRole('button', { name: '요구사항으로' }))
    expect(JSON.parse(screen.getByLabelText('view').textContent ?? '')).toEqual({
      page: 'control_detail',
      target_code: 'T-SDLA',
      control_code: 'SM-1',
    })
  })

  it('화면이 알게 된 제품 코드를 덧붙이고, 이동하면 버린다', () => {
    render(
      <MemoryRouter initialEntries={['/targets/T-IS2000-SL2']}>
        <ScreenContextProvider>
          <Probe />
          <WithExtra />
        </ScreenContextProvider>
      </MemoryRouter>,
    )
    expect(JSON.parse(screen.getByLabelText('view').textContent ?? '')).toEqual({
      page: 'target_detail',
      target_code: 'T-IS2000-SL2',
      product_code: 'IS-2000',
    })
  })
})
