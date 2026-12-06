import { describe, expect, it } from 'vitest'
import { MAX_MARKDOWN_LINE, parseMarkdown } from './answerMarkdown'

describe('완성된 답과 번호·머리표', () => {
  const dump = (b: ReturnType<typeof parseMarkdown>) => JSON.stringify(b)
  it('완성된 답에서는 42.·3)·-·** 줄이 글자로 남는다', () => {
    for (const line of ['42.', '3)', '-', '**']) {
      const b = parseMarkdown(`앞 문장\n${line}\n뒤 문장`)
      expect(dump(b)).toContain(line)
    }
    const last = parseMarkdown('앞 문장\n42.')
    expect(last).toHaveLength(1)
    expect(dump(last)).toContain('42.')
  })
  it('스트리밍 중에도 마지막 줄이 아니면 그대로, 마지막 줄의 표지만 숨긴다', () => {
    expect(dump(parseMarkdown('42.\n다음', { streaming: true }))).toContain('42.')
    expect(dump(parseMarkdown('앞\n42.', { streaming: true }))).not.toContain('42.')
  })
  it('# 5~6개도 소제목(4단계 모양)으로 그린다', () => {
    expect(parseMarkdown('##### 소제목')[0]).toMatchObject({ type: 'heading', level: 4 })
    expect(parseMarkdown('###### 소제목')[0]).toMatchObject({ type: 'heading', level: 4 })
    expect(parseMarkdown('####### 일곱')[0].type).toBe('paragraph')
  })
  it('닫는 # 열은 떼고, 제목 안의 #은 남긴다', () => {
    expect(parseMarkdown('## 제목 ##')[0]).toMatchObject({ inlines: [{ kind: 'text', text: '제목' }] })
    expect(parseMarkdown('## C#')[0]).toMatchObject({ inlines: [{ kind: 'text', text: 'C#' }] })
  })
  it('번호 목록은 모델이 쓴 번호를 보존한다', () => {
    expect(parseMarkdown('3. 가\n5. 나')[0]).toMatchObject({ type: 'ol', start: 3, numbers: [3, 5] })
  })
})

describe('성능(역추적 폭주 방어)', () => {
  const time = (s: string) => {
    const t = performance.now()
    parseMarkdown(s)
    return performance.now() - t
  }
  it('공백 2만 자 + x', () => {
    expect(time('# a' + ' '.repeat(20000) + 'x')).toBeLessThan(200)
  })
  it('# 4만 자 + x', () => {
    expect(time('# a' + '#'.repeat(40000) + 'x')).toBeLessThan(200)
  })
  it('공백 2천 자 + x(정상 길이 줄)', () => {
    expect(time('# a' + ' '.repeat(2000) + 'x')).toBeLessThan(50)
  })
  it('"- " 반복 구분선 모양과 ** 반복', () => {
    expect(time('- '.repeat(2400) + 'x')).toBeLessThan(200)
    expect(time('**a'.repeat(1600))).toBeLessThan(200)
  })
  it('200KB 답 전체', () => {
    const line = '### 제목 **굵게** 와 `코드` 그리고 - 평문 입니다 1. 2. ###'
    const big = Array.from({ length: 6000 }, (_, i) =>
      i % 4 === 0 ? `- 항목 ${line}` : i % 4 === 1 ? line : i % 4 === 2 ? '' : `3) ${line}`,
    ).join('\n')
    expect(big.length).toBeGreaterThan(200_000)
    expect(time(big)).toBeLessThan(200)
  })
  it('지나치게 긴 줄은 평문으로 둔다', () => {
    const b = parseMarkdown('# ' + '가'.repeat(MAX_MARKDOWN_LINE))
    expect(b).toHaveLength(1)
    expect(b[0].type).toBe('paragraph')
  })
})

describe('표 문법 줄', () => {
  it('구분 줄을 버리고 각 행을 "셀 · 셀" 목록 항목으로 푼다(세로 막대 없음)', () => {
    const b = parseMarkdown('| 목표 | 진척 |\n|---|---:|\n| T-SDLA | 38.3% |\n| T-IS2000-SL2 | 20.8% |')
    expect(b).toHaveLength(1)
    const ul = b[0] as { type: 'ul'; items: { kind: string; text: string }[][] }
    expect(ul.type).toBe('ul')
    expect(ul.items).toHaveLength(3)
    const flat = ul.items.map((it) => it.map((s) => s.text).join(''))
    expect(flat).toEqual(['목표 · 진척', 'T-SDLA · 38.3%', 'T-IS2000-SL2 · 20.8%'])
    expect(JSON.stringify(b)).not.toContain('|')
    expect(ul.items[0].every((s) => s.kind !== 'text' || s.text === ' · ')).toBe(true)
  })
  it('셀 안의 굵게와 스트리밍 중간 행도 깨지지 않는다', () => {
    const b = parseMarkdown('| **a** | b\n| c')
    expect(JSON.stringify(b)).not.toContain('|')
  })
  it('| 반복 긴 입력도 빠르다', () => {
    const t = performance.now()
    parseMarkdown('|'.repeat(4900) + '\n' + '| a '.repeat(1200))
    parseMarkdown('|'.repeat(200_000))
    expect(performance.now() - t).toBeLessThan(200)
  })
})
