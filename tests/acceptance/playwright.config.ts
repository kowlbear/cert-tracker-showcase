import { defineConfig } from '@playwright/test'

// 로컬 데모 인수 테스트. ./lab.sh accept 가 일회용 DB·api·web 을 띄우고 아래 환경 변수를 넘긴다.
// 시나리오는 한 DB 위에서 이어서 돈다(쓰기 흐름이 서로 겹치지 않게 파일 이름 순서가 곧 실행 순서).
//   ui    : 모델 없이 도는 화면·API 흐름
//   model : 실제 AI 게이트웨이·모델이 필요한 코파일럿 답변(--model 일 때만). 실패는 있는 그대로 기록한다.
const web = process.env.ACCEPT_WEB_URL ?? 'http://127.0.0.1:8013'

export default defineConfig({
  testDir: './specs',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: true,
  reporter: [['list'], ['json', { outputFile: process.env.PLAYWRIGHT_JSON_OUTPUT_NAME ?? '../../tmp/accept-playwright.json' }]],
  use: {
    baseURL: web,
    locale: 'ko-KR',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  outputDir: '../../tmp/accept-artifacts',
  // 정의 순서가 실행 순서다: model 이 먼저 돈다(기준 수치 20.8/42를 바꾸는 ui 쓰기 시나리오 S4 보다 앞)
  projects: [
    // 3b 로컬 모델은 한 답에 1~3분 걸릴 수 있다
    { name: 'model', testMatch: /\.model\.spec\.ts$/, timeout: 360_000, expect: { timeout: 10_000 } },
    { name: 'ui', testIgnore: /\.model\.spec\.ts$/, timeout: 60_000, expect: { timeout: 10_000 } },
  ],
})
