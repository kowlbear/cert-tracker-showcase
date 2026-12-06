import { expect, test } from '@playwright/test'
import { ADMIN, EDITOR, apiGet, apiToken, loginUi, progress } from './helpers'

const CODES = ['CR 1.7', 'CR 1.5', 'CR 1.11']
const TITLE = 'IS-2000 비밀번호 정책 검증 보고서'

async function approvedCounts(request: any, h: Record<string, string>): Promise<Record<string, number>> {
  const items = (await apiGet(request, h, '/targets/T-IS2000-SL2/controls?limit=500')).items
  return Object.fromEntries(CODES.map((c) => [c, items.find((i: any) => i.control_code === c).approved_evidence_count]))
}

// 시나리오 3: 이개발(editor)이 올려 3개 요구사항에 연결·승인 요청 → 본인 승인 불가 → 김보안(admin) 승인 → 감사 로그
test('S3 증적 1건을 3개 요구사항에 연결하고 다른 사람이 승인한다', async ({ page, request, browser }) => {
  const adminH = await apiToken(request, ADMIN.email)
  const before = await approvedCounts(request, adminH)
  const progBefore = await progress(request, adminH, 'T-IS2000-SL2')
  expect([progBefore.progress_pct, progBefore.gap_count]).toEqual([20.8, 42])

  // 이개발: 업로드 → 연결 → 승인 요청
  await loginUi(page, EDITOR)
  await page.getByRole('link', { name: '증적' }).click()
  await page.getByRole('textbox', { name: '제목' }).fill(TITLE)
  await page.getByRole('combobox', { name: '유형', exact: true }).selectOption('test_report')
  await page.getByRole('form', { name: '증적 업로드' }).locator('input[type=file]').setInputFiles({
    name: 'password-policy-report.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4 password policy verification report (acceptance)\n'),
  })
  await page.getByRole('button', { name: '업로드' }).click()
  await expect(page.getByRole('heading', { name: /^증적 EV-/ })).toBeVisible()
  const code = (await page.getByRole('heading', { name: /^증적 EV-/ }).innerText()).replace('증적 ', '')

  const link = page.getByRole('form', { name: '요구사항 연결' })
  await link.getByRole('combobox', { name: '목표' }).selectOption('T-IS2000-SL2')
  for (const c of CODES) {
    await link.getByRole('textbox', { name: '요구사항 찾기' }).fill(c)
    await link.getByRole('listitem').filter({ hasText: new RegExp(String.raw`^\s*${c.replace('.', String.raw`\.`)}\s`) }).getByRole('checkbox').check()
  }
  await link.getByRole('button', { name: '선택한 3개 연결' }).click()
  await expect(page.getByRole('heading', { name: '연결된 요구사항' })).toBeVisible()
  for (const c of CODES) await expect(page.getByRole('main')).toContainText(c)

  await page.getByRole('button', { name: '검토 요청(제출)' }).click()
  await expect(page.getByText('승인 대기').first()).toBeVisible()
  // 이개발은 승인할 수 없다(DB 트리거 → 409)
  await page.getByRole('button', { name: '승인', exact: true }).click()
  await expect(page.getByText('작성자 본인은 승인할 수 없습니다')).toBeVisible()
  await expect(page.getByText('승인 대기').first()).toBeVisible()

  // 김보안: 새 탭(새 세션)에서 승인
  const ctx = await browser.newContext()
  const admin = await ctx.newPage()
  await loginUi(admin, ADMIN)
  await admin.goto(`/evidence/${code}`)
  await admin.getByRole('button', { name: '승인', exact: true }).click()
  await expect(admin.getByText('현재 버전은 승인되었습니다')).toBeVisible()
  await expect(admin.getByRole('main').getByText('승인됨', { exact: true }).first()).toBeVisible()

  // 요구사항별 승인된 증적 수 +1, 진척·갭은 그대로
  const after = await approvedCounts(request, adminH)
  for (const c of CODES) expect(after[c], c).toBe(before[c] + 1)
  const progAfter = await progress(request, adminH, 'T-IS2000-SL2')
  expect([progAfter.progress_pct, progAfter.gap_count]).toEqual([20.8, 42])
  await admin.goto(`/targets/T-IS2000-SL2/controls/${encodeURIComponent('CR 1.7')}`)
  await expect(admin.getByText(/승인된 증적 \d+건/)).toContainText(`승인된 증적 ${after['CR 1.7']}건`)

  // 감사 로그: 제출 → 승인 순서, 해시 체인 검증 통과(화면)
  const trail = await apiGet(request, adminH, `/audit?object_id=${code}&object_type=evidence`)
  const actions = trail.items.map((e: any) => e.action)
  expect(actions.indexOf('evidence.submitted')).toBeGreaterThanOrEqual(0)
  expect(actions.indexOf('evidence.approved')).toBeGreaterThan(actions.indexOf('evidence.submitted'))
  await admin.goto('/audit')
  await admin.getByRole('textbox', { name: '대상 ID 또는 증적 코드' }).fill(code)
  await admin.getByRole('button', { name: '조회' }).click()
  await expect(admin.getByRole('cell', { name: 'evidence.approved' })).toBeVisible()
  await admin.getByRole('button', { name: '체인 검증 실행' }).click()
  await expect(admin.getByRole('status', { name: '체인 검증 결과' })).toContainText('체인이 유효합니다')
  await ctx.close()
})
