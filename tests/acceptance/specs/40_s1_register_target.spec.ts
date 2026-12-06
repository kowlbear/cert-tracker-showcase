import { expect, test } from '@playwright/test'
import { ADMIN, apiGet, apiToken, loginUi, progress } from './helpers'

// 시나리오 1: 제품 등록 → 4-2 NDR SL-2 기준선으로 목표 생성 → 요구사항 자동 생성. (일회용 DB에서만 쓴다)
test('S1 제품 IS-3000 등록 → 목표 T-IS3000-SL2 생성 → 요구사항이 모두 펼쳐지고 진척 0.0%', async ({ page, request }) => {
  const h = await apiToken(request, ADMIN.email)
  const profiles = await apiGet(request, h, '/profiles')
  const baseline = profiles.items.find((p: any) => /4-2 SL-2 기준선 \(NDR\)/.test(p.name) && p.published_at)
  expect(baseline, '4-2 NDR SL-2 기준선').toBeTruthy()
  await loginUi(page, ADMIN)

  await page.getByRole('link', { name: '제품' }).click()
  await page.getByRole('textbox', { name: '제품 코드' }).fill('IS-3000')
  await page.getByRole('textbox', { name: '제품 이름' }).fill('IS-3000 네트워크 탐지 장비')
  await page.getByRole('combobox', { name: '유형', exact: true }).selectOption('digital_product')
  await page.getByRole('combobox', { name: '구성요소 유형' }).selectOption('NDR')
  await page.getByRole('button', { name: '등록' }).click()
  await expect(page.getByRole('status').filter({ hasText: '제품 IS-3000을(를) 등록했습니다' })).toBeVisible()

  await page.getByRole('link', { name: '인증 목표 만들기' }).click()
  await page.getByRole('textbox', { name: '목표 코드' }).fill('T-IS3000-SL2')
  await page.getByRole('textbox', { name: '목표 이름(비우면 코드)' }).fill('IS-3000 SL-2')
  await page.getByRole('combobox', { name: /^제품\(4-1/ }).selectOption('IS-3000')
  await page.getByRole('combobox', { name: '기준선', exact: true }).selectOption(baseline.id)
  await page.getByRole('combobox', { name: '인증 방식' }).selectOption('IECEE_CB')
  await page.getByRole('button', { name: '목표 만들기' }).click()
  await expect(page.getByRole('heading', { name: '인증 목표 T-IS3000-SL2' })).toBeVisible()

  // 기준선의 요구사항 수(db: profile_control)만큼 생기고, 진척 0.0%·갭 = 요구사항 수
  const p = await progress(request, h, 'T-IS3000-SL2')
  expect(p.progress_pct).toBe(0.0)
  expect(p.total).toBe(baseline.control_count)
  expect(p.gap_count).toBe(baseline.control_count)
  await expect(page.locator('dl.kv')).toContainText('0%')

  // 기존 목표 수치는 그대로
  expect((await progress(request, h, 'T-SDLA'))).toMatchObject({ progress_pct: 38.3, gap_count: 29 })
  expect((await progress(request, h, 'T-IS2000-SL2'))).toMatchObject({ progress_pct: 20.8, gap_count: 42 })
})
