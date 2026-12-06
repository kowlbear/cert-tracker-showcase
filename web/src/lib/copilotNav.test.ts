import { describe, expect, it } from 'vitest'
import type { CopilotEvent } from '../api/copilot'
import type { Citation } from '../api/copilot'
import { toCopilotEvent } from '../api/copilot'
import {
  citationChipText,
  citationPath,
  describeView,
  quickQuestions,
  stripVersionTail,
  toolLabel,
} from './copilotNav'
import { applyEvent, newTurn, runningStep } from './copilotTurn'

describe('citationPath', () => {
  it('목표는 목표 화면으로', () => {
    expect(citationPath({ type: 'target', id: 'T-SDLA', title: 't' })).toBe('/targets/T-SDLA')
  })
  it('요구사항은 목표 문맥이 있으면 목표 안 화면, 없으면 카탈로그', () => {
    const c = { type: 'control', id: 'CR 1.7', title: 'x' } as const
    expect(citationPath(c, { page: 'target_detail', target_code: 'T-IS2000-SL2' })).toBe(
      '/targets/T-IS2000-SL2/controls/CR%201.7',
    )
    expect(citationPath(c, { page: 'catalog' })).toBe('/controls/CR%201.7')
    expect(citationPath(c)).toBe('/controls/CR%201.7')
  })
  it('증적은 버전 꼬리를 떼고 코드로', () => {
    expect(citationPath({ type: 'evidence', id: 'EV-0006 v2', title: '' })).toBe('/evidence/EV-0006')
    expect(citationPath({ type: 'evidence', id: 'EV-0006', title: '' })).toBe('/evidence/EV-0006')
    expect(stripVersionTail('EV-0012 v2')).toBe('EV-0012')
    expect(stripVersionTail('EV-DEV2')).toBe('EV-DEV2')
    expect(stripVersionTail('EV-0012v2')).toBe('EV-0012v2')
  })
  it('모르는 유형은 링크가 아니고 문구에 undefined가 없다', () => {
    const c = { type: 'weird', id: 'X-1', title: 't' } as unknown as Citation
    expect(citationPath(c)).toBeNull()
    expect(citationChipText(c)).toBe('[근거 X-1]')
    expect(citationChipText({ type: 'evidence', id: 'EV-0008 v3', title: '' })).toBe('[증적 EV-0008]')
    expect(citationChipText({ type: 'target', id: 'T-SDLA', title: '' })).toBe('[목표 T-SDLA]')
    expect(toolLabel('list_deadlines')).toBe('기한')
    expect(toolLabel('unknown_tool')).toBe('일부 조회')
  })
  it('감사는 admin이면 감사 로그, 아니면 승인 이력', () => {
    const c = { type: 'audit', id: 'x', title: '' } as const
    expect(citationPath(c, undefined, true)).toBe('/audit')
    expect(citationPath(c, undefined, false)).toBe('/audit/approvals')
  })
})

describe('빠른 질문·화면 문맥', () => {
  it('항상 4개이고 목표·요구사항이 문구에 반영된다', () => {
    const none = quickQuestions({ page: 'dashboard' })
    expect(none).toHaveLength(4)
    expect(none.find((q) => q.key === 'S3')?.disabled).toBe(true)
    const withCtx = quickQuestions({ page: 'control_detail', target_code: 'T-A', control_code: 'CR 1.7' })
    expect(withCtx[0].question).toContain('T-A')
    expect(withCtx[2].question).toContain('CR 1.7')
    expect(withCtx[2].disabled).toBe(false)
  })
  it('첨부 문맥을 사람이 읽는 문장으로', () => {
    expect(describeView({ page: 'control_detail', target_code: 'T-A', control_code: 'CR 1.7' })).toBe(
      '요구사항 · 목표 T-A · 요구사항 CR 1.7',
    )
  })
})

describe('toCopilotEvent', () => {
  it('모르는 이벤트 이름과 깨진 JSON, 객체가 아닌 값은 무시한다', () => {
    expect(toCopilotEvent({ event: 'mystery', data: '{}' })).toBeNull()
    expect(toCopilotEvent({ event: 'token', data: '{깨진' })).toBeNull()
    expect(toCopilotEvent({ event: 'token', data: '"문자열"' })).toBeNull()
    expect(toCopilotEvent({ event: 'token', data: 'null' })).toBeNull()
    expect(toCopilotEvent({ event: 'token', data: '{"text":"가"}' })).toEqual({
      type: 'token',
      data: { text: '가' },
    })
  })
})

describe('applyEvent', () => {
  const ev = (type: string, data: unknown) => ({ type, data }) as CopilotEvent
  it('단계 시작·종료와 retry 초기화', () => {
    let t = newTurn('1', 'q', { page: 'dashboard' })
    t = applyEvent(t, ev('agent', { name: 'router', step: 'start' }))
    expect(runningStep(t)).toBe('router')
    t = applyEvent(t, ev('agent', { name: 'router', step: 'end' }))
    expect(runningStep(t)).toBeNull()
    t = applyEvent(t, ev('token', { text: '가' }))
    t = applyEvent(t, ev('token', { text: '나' }))
    t = applyEvent(t, ev('citation', { type: 'target', id: 'T', title: 't' }))
    expect(t.text).toBe('가나')
    t = applyEvent(t, ev('agent', { name: 'critic', step: 'retry' }))
    expect(t).toMatchObject({ text: '', citations: [], retrying: true })
    t = applyEvent(t, ev('token', { text: '다' }))
    expect(t).toMatchObject({ text: '다', retrying: false })
  })
})
