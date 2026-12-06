import { expect, test } from '@playwright/test'
import { ADMIN, EDITOR, apiGet, apiToken, loginUi, seedPendingProposal } from './helpers'

const TITLE = '비밀번호 정책 검증 테스트'

// 시나리오 6의 "확인 카드 → 확인해야만 반영 → 출처 copilot_proposal" 흐름을 모델 없이 검증한다(대체 검증).
// 모델 호출 부분(질문 → 제안 도구 호출)만 SSE 응답으로 대신하고, 제안 행(pending)은 실제 서비스로 만들며,
// 카드 표시·확인 버튼·확인 API·작업 생성은 모두 실제 화면과 실제 api 다.
// 실제 모델이 제안 도구를 부르는지는 60_s6_copilot_task.model.spec.ts 가 따로 본다.
test('S6(대체) 제안 확인 카드: 확인 전에는 작업이 늘지 않고, 확인하면 정확히 1건 생기며 출처는 copilot_proposal', async ({ page, request }) => {
  const h = await apiToken(request, ADMIN.email)
  const target = await apiGet(request, h, '/targets/T-IS2000-SL2')
  const tc = (await apiGet(request, h, '/targets/T-IS2000-SL2/controls?limit=500')).items.find(
    (i: any) => i.control_code === 'CR 1.7',
  )
  // 같은 제목의 작업이 이미 있을 수 있다(앞의 모델 S6 테스트가 같은 제목으로 작업을 만들 수 있다). 전후 비교로 본다:
  // 시작 시점의 같은 제목 작업 id 를 기억해 두고, "이번 확인으로 생긴 작업"은 그 id 집합에 없던 것으로 가려낸다.
  const sameTitleIds = async () =>
    ((await apiGet(request, h, `/tasks?target_control_id=${tc.target_control_id}`)).items as any[])
      .filter((t) => t.title === TITLE)
      .map((t) => t.task_id as string)
  const idsAtStart = await sameTitleIds()

  let proposalId = ''
  await page.route('**/api/v1/copilot/sessions/*/messages', async (route) => {
    const sessionId = new URL(route.request().url()).pathname.split('/')[5]
    proposalId = seedPendingProposal({
      memberId: '00000000-0000-0000-0000-0000000a0001',
      role: 'admin',
      sessionId,
      kind: 'task',
      payload: {
        schema: 'copilot_proposal.task/v1',
        request_id: 'req-accept-s6',
        task_create: {
          target: target.target_id,
          target_control_id: tc.target_control_id,
          title: TITLE,
          due_date: null,
        },
        summary: { target_code: 'T-IS2000-SL2', control_code: 'CR 1.7', title: TITLE, due_date: null },
      },
    })
    const ev = (name: string, data: unknown) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`
    await route.fulfill({
      status: 200,
      headers: { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' },
      body:
        ev('agent', { name: 'worker', step: 'start' }) +
        ev('token', { text: '작업 생성을 제안합니다. 아래 카드에서 확인해 주세요.' }) +
        ev('proposal', {
          proposal_id: proposalId,
          kind: 'task',
          summary: { target_code: 'T-IS2000-SL2', control_code: 'CR 1.7', title: TITLE, due_date: null },
          status: 'pending',
        }) +
        ev('done', { message_id: '00000000-0000-0000-0000-000000000000', scenario: 'S4', citation_count: 0 }),
    })
  })

  await loginUi(page, ADMIN)
  await page.getByRole('textbox', { name: '코파일럿에 질문' }).fill('CR 1.7 작업 하나 만들어줘. 비밀번호 정책 검증 테스트로')
  await page.getByRole('button', { name: '보내기' }).click()

  const card = page.getByRole('region', { name: '작업 생성 제안' }).or(page.locator('section.proposal'))
  await expect(card).toBeVisible()
  await expect(card).toContainText('CR 1.7')
  await expect(card).toContainText(TITLE)
  expect(proposalId).not.toBe('')

  // 확인 전: 작업 목록에 새 작업이 없다(API와 요구사항 화면 모두)
  expect((await sameTitleIds()).sort()).toEqual([...idsAtStart].sort())
  const proposal = await apiGet(request, h, `/copilot/proposals/${proposalId}`)
  expect(proposal.status).toBe('pending')

  await card.getByRole('button', { name: '확인' }).click()
  await expect(card.getByText('반영되었습니다')).toBeVisible()

  const after = ((await apiGet(request, h, `/tasks?target_control_id=${tc.target_control_id}`)).items as any[]).filter(
    (t) => t.title === TITLE,
  )
  expect(after).toHaveLength(idsAtStart.length + 1) // 확인 뒤 정확히 1건 늘었다
  const created = after.filter((t) => !idsAtStart.includes(t.task_id))
  expect(created).toHaveLength(1)
  expect(created[0].source).toBe('copilot_proposal')
  await card.getByRole('link', { name: '결과 보기' }).click()
  await expect(page.getByRole('main')).toContainText(TITLE)
})

test('S6(대체) 편집자 이개발도 같은 카드로 취소하면 아무것도 반영되지 않는다', async ({ page, request }) => {
  const h = await apiToken(request, EDITOR.email)
  const tc = (await apiGet(request, h, '/targets/T-IS2000-SL2/controls?limit=500')).items.find(
    (i: any) => i.control_code === 'CR 1.5',
  )
  const target = await apiGet(request, h, '/targets/T-IS2000-SL2')
  const T = '취소 시험 작업'
  await page.route('**/api/v1/copilot/sessions/*/messages', async (route) => {
    const sessionId = new URL(route.request().url()).pathname.split('/')[5]
    const id = seedPendingProposal({
      memberId: '00000000-0000-0000-0000-0000000a0002',
      role: 'editor',
      sessionId,
      kind: 'task',
      payload: {
        schema: 'copilot_proposal.task/v1',
        request_id: 'req-accept-s6b',
        task_create: { target: target.target_id, target_control_id: tc.target_control_id, title: T, due_date: null },
        summary: { target_code: 'T-IS2000-SL2', control_code: 'CR 1.5', title: T, due_date: null },
      },
    })
    const ev = (name: string, data: unknown) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`
    await route.fulfill({
      status: 200,
      headers: { 'content-type': 'text/event-stream' },
      body:
        ev('token', { text: '제안합니다.' }) +
        ev('proposal', { proposal_id: id, kind: 'task', summary: { target_code: 'T-IS2000-SL2', control_code: 'CR 1.5', title: T, due_date: null }, status: 'pending' }) +
        ev('done', { message_id: '00000000-0000-0000-0000-000000000000', scenario: 'S4', citation_count: 0 }),
    })
  })
  await loginUi(page, EDITOR)
  await page.getByRole('textbox', { name: '코파일럿에 질문' }).fill('CR 1.5 작업 하나 만들어줘')
  await page.getByRole('button', { name: '보내기' }).click()
  const card = page.locator('section.proposal')
  await expect(card).toBeVisible()
  await card.getByRole('button', { name: '취소' }).click()
  await expect(card.getByText('반영된 것은 없습니다')).toBeVisible()
  const tasks = (await apiGet(request, h, `/tasks?target_control_id=${tc.target_control_id}`)).items
  expect(tasks.filter((t: any) => t.title === T)).toHaveLength(0)
})
