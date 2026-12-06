import { expect, test } from '@playwright/test'
import { ADMIN, loginUi } from './helpers'

// 임베딩 적재(embed_ingest, bge-m3)가 되어 있어야 하이브리드 검색이 의미 검색까지 쓴다.
// ./lab.sh accept 의 기본 설정은 적재를 하고, --skip-embed 면 이 시나리오는 키워드 결과만 본다.
test('S9 요구사항 검색: "비밀번호" 상위 3건 안에 CR 1.7', async ({ page }) => {
  await loginUi(page, ADMIN)
  await page.getByRole('link', { name: '카탈로그' }).click()
  await page.getByRole('searchbox', { name: '요구사항 검색' }).fill('비밀번호')
  await page.getByRole('button', { name: '검색' }).click()
  const hits = page.locator('main ul').first().locator('li')
  await expect(hits.first()).toBeVisible({ timeout: 40_000 })
  const top3 = (await hits.allTextContents()).slice(0, 3).join(' | ')
  expect(top3, `상위 3건: ${top3}`).toContain('CR 1.7')
})
