import { expect, test } from '@playwright/test'
import { ADMIN, apiGet, apiToken, loginUi } from './helpers'

// 시나리오 2(앞부분): 대시보드 숫자. 코파일럿 답변·근거 칩은 10_s2_copilot.model.spec.ts(실제 모델).
test('S2 대시보드: T-SDLA 38.3%·갭 29, T-IS2000-SL2 20.8%·갭 42', async ({ page, request }) => {
  await loginUi(page, ADMIN)
  const sdla = page.locator('table').first().getByRole('row', { name: /^T-SDLA/ })
  await expect(sdla).toContainText('38.3%')
  await expect(sdla.getByRole('cell').nth(3)).toHaveText('29') // 갭 열
  const sl2 = page.locator('table').first().getByRole('row', { name: /^T-IS2000-SL2/ })
  await expect(sl2).toContainText('20.8%')
  await expect(sl2.getByRole('cell').nth(3)).toHaveText('42')
  // 화면의 숫자는 코파일럿이 읽는 것과 같은 뷰에서 온 API 값이다
  const h = await apiToken(request, ADMIN.email)
  const dash = await apiGet(request, h, '/dashboard')
  const nums = Object.fromEntries(dash.targets.map((t: any) => [t.target_code, [t.progress_pct, t.gap_count]]))
  expect(nums['T-SDLA']).toEqual([38.3, 29])
  expect(nums['T-IS2000-SL2']).toEqual([20.8, 42])
  await expect(page.getByText('기준일 2026-12-10')).toBeVisible()
})
