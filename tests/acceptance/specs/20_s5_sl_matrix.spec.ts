import { expect, test } from '@playwright/test'
import { ADMIN, loginUi } from './helpers'

test('S5 SL 갭 매트릭스: FR1~FR7 모두 목표 SL 2, 달성 SL 1', async ({ page }) => {
  await loginUi(page, ADMIN)
  await page.getByRole('link', { name: 'T-IS2000-SL2' }).first().click()
  await expect(page.getByRole('heading', { name: '인증 목표 T-IS2000-SL2' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'SL(보안 수준) 갭 매트릭스' })).toBeVisible()
  const matrix = page.locator('table', { has: page.getByRole('columnheader', { name: '달성 SL' }) })
  const rows = matrix.locator('tbody tr')
  await expect(rows).toHaveCount(7)
  for (let i = 1; i <= 7; i++) {
    const row = rows.nth(i - 1)
    await expect(row.getByRole('rowheader')).toContainText(`FR${i}`)
    await expect(row.getByRole('cell').nth(0)).toHaveText('2') // 목표 SL
    await expect(row.getByRole('cell').nth(1)).toHaveText('1') // 달성 SL
  }
})
