import { expect, test } from '@playwright/test'
import { ADMIN, apiGet, apiToken, loginUi, progress } from './helpers'

// 시나리오 4. 진척 수치가 바뀌므로 이 파일은 마지막에 돈다(파일 이름 순서).
test('S4 요구사항 제외: 사유 없이는 저장되지 않고, 사유 입력·승인 뒤 FR1 적용 대상이 1 줄고 진척이 다시 계산된다', async ({ page, request }) => {
  const h = await apiToken(request, ADMIN.email)
  const row = (await apiGet(request, h, '/targets/T-IS2000-SL2/controls?limit=500')).items.find(
    (i: any) => i.control_code === 'CR 1.12',
  )
  const fr1Before = (await progress(request, h, 'T-IS2000-SL2')).groups.find((g) => g.group_code === 'FR1')!
  const headBefore = await progress(request, h, 'T-IS2000-SL2')

  await loginUi(page, ADMIN)
  await page.goto(`/targets/T-IS2000-SL2/controls/${encodeURIComponent('CR 1.12')}`)
  const panel = page.getByRole('region', { name: '제외' })
  // 사유 없이 제외 요청 → 저장되지 않고 사유 입력을 요구한다
  await panel.getByRole('button', { name: '제외 요청' }).click()
  await expect(panel.getByRole('alert')).toContainText('제외 사유를 입력하세요')
  const unchanged = (await apiGet(request, h, '/targets/T-IS2000-SL2/controls?limit=500')).items.find(
    (i: any) => i.control_code === 'CR 1.12',
  )
  expect(unchanged.exclusion_state ?? null).toBe(row.exclusion_state ?? null)
  expect(unchanged.status).toBe(row.status)

  // 사유 입력 → 요청 → 승인
  await panel.getByRole('textbox', { name: '제외 사유(필수)' }).fill('해당 기능이 없는 구성 (인수 테스트)')
  await panel.getByRole('button', { name: '제외 요청' }).click()
  await expect(panel.getByText('제외 요청 중입니다')).toBeVisible()
  await panel.getByRole('textbox', { name: '제외 사유(필수)' }).fill('해당 기능이 없는 구성 (인수 테스트)')
  await panel.getByRole('button', { name: '제외 승인' }).click()
  await expect(panel.getByText('이 요구사항은 제외되었습니다')).toBeVisible()

  const fr1After = (await progress(request, h, 'T-IS2000-SL2')).groups.find((g) => g.group_code === 'FR1')!
  expect(fr1After.total).toBe(fr1Before.total - 1)
  expect(fr1After.excluded).toBe(fr1Before.excluded + 1)
  const headAfter = await progress(request, h, 'T-IS2000-SL2')
  expect(headAfter.total).toBe(headBefore.total - 1)
  expect(headAfter.progress_pct).not.toBe(headBefore.progress_pct) // 다시 계산됨(20.8 → 21.2)
  // 화면의 FR1 줄도 새 값
  await page.goto('/targets/T-IS2000-SL2')
  await expect(page.getByRole('row', { name: /FR1/ }).first()).toContainText(`${fr1After.done}/${fr1After.total}`)
})
