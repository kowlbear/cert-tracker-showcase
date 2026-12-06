import { execFileSync } from 'node:child_process'
import { expect, type APIRequestContext, type Page } from '@playwright/test'

export const API = process.env.ACCEPT_API_URL ?? 'http://127.0.0.1:8012'
export const DB = process.env.ACCEPT_DATABASE ?? 'tracker_accept'
export const DB_CONTAINER = process.env.ACCEPT_DB_CONTAINER ?? 'cert-tracker-db-1'
export const API_CONTAINER = process.env.ACCEPT_API_CONTAINER ?? 'accept-api'

// 시드(db/demo_seed.sql)의 데모 계정. 로컬 개발용 dev-login 전용(가상 인물)
export const ADMIN = { email: 'security@demo.example', name: '김보안' }
export const EDITOR = { email: 'dev@demo.example', name: '이개발' }
export const OTHER_ADMIN = { email: 'admin@other.example', name: '타사관리자' }
export const DEMO_ORG = '00000000-0000-0000-0000-00000000d001'
export const OTHER_ORG = '00000000-0000-0000-0000-00000000e001'

/** 화면에서 개발용 로그인(이메일 입력 → 로그인). 세션은 탭의 sessionStorage 에만 남는다. */
export async function loginUi(page: Page, who: { email: string; name: string }): Promise<void> {
  await page.goto('/login')
  await page.getByRole('textbox', { name: '이메일' }).fill(who.email)
  await page.getByRole('button', { name: '로그인' }).click()
  await expect(page.getByRole('heading', { name: '대시보드' })).toBeVisible()
  await expect(page.locator('.topbar__who')).toContainText(who.name)
}

export async function apiToken(request: APIRequestContext, email: string): Promise<Record<string, string>> {
  const res = await request.post(`${API}/api/v1/auth/dev-login`, { data: { email } })
  expect(res.status(), await res.text()).toBe(200)
  const body = await res.json()
  return { Authorization: `Bearer ${body.access_token}` }
}

export async function apiGet<T = any>(request: APIRequestContext, h: Record<string, string>, path: string): Promise<T> {
  const res = await request.get(`${API}/api/v1${path}`, { headers: h })
  expect(res.status(), `${path}: ${await res.text()}`).toBe(200)
  return (await res.json()) as T
}

export interface Progress {
  progress_pct: number
  gap_count: number
  total: number
  done: number
  groups: { group_code: string; total: number; done: number; excluded: number }[]
}

export async function progress(request: APIRequestContext, h: Record<string, string>, target: string): Promise<Progress> {
  return apiGet<Progress>(request, h, `/targets/${target}/progress`)
}

/** 일회용 사본 DB 를 migrator 로 읽는다(검증 전용·읽기 SQL 만). 공용 tracker 는 거부한다. */
export function sqlRead(sql: string): string {
  if (!/^tracker_accept(_[a-z0-9_]+)?$/.test(DB)) throw new Error(`refusing database ${DB}`)
  if (!/^\s*select\b/i.test(sql)) throw new Error('sqlRead runs SELECT only')
  return execFileSync(
    'docker',
    ['exec', '-e', `PGPASSWORD=${process.env.PGPASSWORD ?? 'migrator-local-only'}`, DB_CONTAINER, 'psql', '-U', 'migrator', '-d', DB, '-At', '-c', sql],
    { encoding: 'utf8' },
  ).trim()
}

/** 모델 없이 pending 제안 한 건을 만든다(테스트 전용). 실제 서비스(proposal_service.create_proposal)를 api 컨테이너 안에서 호출한다. */
export function seedPendingProposal(args: {
  memberId: string
  role: string
  sessionId: string
  kind: string
  payload: unknown
}): string {
  const py = `
import json, sys, uuid
from app.db.session import get_session_factory, org_session
from app.services import proposal_service
from app.services.authz import Principal
a = json.load(sys.stdin)
org = uuid.UUID("${DEMO_ORG}")
p = Principal("member", a["memberId"], org, a["role"])
with org_session(org, get_session_factory()) as s:
    out = proposal_service.create_proposal(s, p, copilot_session_id=uuid.UUID(a["sessionId"]), kind=a["kind"], payload=a["payload"], reason="인수 테스트 제안")
print(out["proposal_id"])
`
  return execFileSync('docker', ['exec', '-i', API_CONTAINER, 'python', '-c', py], {
    input: JSON.stringify(args),
    encoding: 'utf8',
  }).trim()
}

/** 코파일럿 패널에 질문하고 스트림이 끝날 때까지(done·error·중단) 기다린 뒤 마지막 턴의 답변 글을 돌려준다. */
export async function askCopilot(page: Page, question: string): Promise<{ answer: string; alert: string }> {
  await page.getByRole('textbox', { name: '코파일럿에 질문' }).fill(question)
  await page.getByRole('button', { name: '보내기' }).click()
  await page.waitForFunction(
    () => {
      const m = document.querySelector('.messages')
      return !!m && m.getAttribute('aria-busy') === 'false' && !!m.querySelector('.msg--assistant')
    },
    undefined,
    { timeout: 330_000 },
  )
  const turn = page.locator('.messages .turn').last()
  const answer = (await turn.locator('.answer').allInnerTexts()).join('\n')
  const alert = (await turn.locator('[role=alert]').allInnerTexts()).join('\n')
  return { answer, alert }
}
