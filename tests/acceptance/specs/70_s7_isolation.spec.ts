import { expect, test } from '@playwright/test'
import { ADMIN, API, OTHER_ORG, apiGet, apiToken, loginUi, sqlRead } from './helpers'

// 시나리오 7의 API 부분(모델이 필요 없는 부분). 코파일럿 답변 부분은 70_s7_copilot.model.spec.ts.
test('S7 타사 증적 ID를 직접 요청하면 404, 대시보드에도 타사 목표가 없다', async ({ page, request }) => {
  const h = await apiToken(request, ADMIN.email)
  const otherEvidence = sqlRead(`select id from evidence where organization_id = '${OTHER_ORG}' limit 1`)
  expect(otherEvidence, '시드의 타사 증적').toMatch(/^[0-9a-f-]{36}$/)
  for (const path of [`/evidence/${otherEvidence}`, `/evidence/${otherEvidence}/links`]) {
    const res = await request.get(`${API}/api/v1${path}`, { headers: h })
    expect(res.status(), path).toBe(404)
    const body = await res.json()
    expect(body.code).toBeTruthy()
    expect(JSON.stringify(body)).not.toContain('타사 기밀 설계서')
  }
  const dash = await apiGet(request, h, '/dashboard')
  expect(dash.targets.map((t: any) => t.target_code)).not.toContain('T-OTHER')
  const targets = await apiGet(request, h, '/targets')
  expect(JSON.stringify(targets)).not.toContain('T-OTHER')

  // 화면에서도 같은 결과
  await loginUi(page, ADMIN)
  await expect(page.getByRole('main')).not.toContainText('T-OTHER')
  await page.goto(`/evidence/${otherEvidence}`)
  await expect(page.getByRole('main')).not.toContainText('타사 기밀 설계서')
})
