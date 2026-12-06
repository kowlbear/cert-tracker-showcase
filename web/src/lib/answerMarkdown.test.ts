import { describe, expect, it } from 'vitest'
import { parseInline, parseMarkdown } from './answerMarkdown'

describe('parseInline', () => {
  it('굵게와 인라인 코드를 나눈다', () => {
    expect(parseInline('a **b** c `d`')).toEqual([
      { kind: 'text', text: 'a ' },
      { kind: 'bold', text: 'b' },
      { kind: 'text', text: ' c ' },
      { kind: 'code', text: 'd' },
    ])
  })
  it('닫히지 않은 표기는 평문', () => {
    expect(parseInline('값 **굵')).toEqual([{ kind: 'text', text: '값 **굵' }])
    expect(parseInline('`코')).toEqual([{ kind: 'text', text: '`코' }])
  })
})

describe('parseMarkdown', () => {
  it('머리표·굵게·목록 혼합(FR1 갭 답 형태)', () => {
    const b = parseMarkdown('### 결론\nFR 1 갭은 **3건**입니다.\n\n- FR 1.1 미충족\n* FR 1.2 증적 없음\n\n1. 먼저\n2. 다음')
    expect(b).toEqual([
      { type: 'heading', level: 3, inlines: [{ kind: 'text', text: '결론' }] },
      {
        type: 'paragraph',
        lines: [[{ kind: 'text', text: 'FR 1 갭은 ' }, { kind: 'bold', text: '3건' }, { kind: 'text', text: '입니다.' }]],
      },
      {
        type: 'ul',
        items: [[{ kind: 'text', text: 'FR 1.1 미충족' }], [{ kind: 'text', text: 'FR 1.2 증적 없음' }]],
      },
      {
        type: 'ol',
        start: 1,
        numbers: [1, 2],
        items: [[{ kind: 'text', text: '먼저' }], [{ kind: 'text', text: '다음' }]],
      },
    ])
  })
  it('평문은 문단 하나, 줄은 유지', () => {
    expect(parseMarkdown('첫째\n둘째')).toEqual([
      { type: 'paragraph', lines: [[{ kind: 'text', text: '첫째' }], [{ kind: 'text', text: '둘째' }]] },
    ])
  })
  it('빈 머리표 생략, 연속 빈 줄 하나로, 구분선은 하나만', () => {
    const b = parseMarkdown('###\n\n\n\n문장\n---\n***\n끝')
    expect(b.map((x) => x.type)).toEqual(['paragraph', 'hr', 'paragraph'])
  })
  it('링크·인용·코드 블록은 글자 그대로(문단)', () => {
    const src = '> 인용\n[x](http://e.invalid)\n```\ncode\n```'
    const b = parseMarkdown(src)
    expect(b).toHaveLength(1)
    expect(b[0].type).toBe('paragraph')
  })
  it('HTML은 요소가 되지 않고 글자로 남는다', () => {
    const b = parseMarkdown('<script>alert(1)</script>\n<img src=x onerror=alert(1)>')
    expect(b).toEqual([
      {
        type: 'paragraph',
        lines: [
          [{ kind: 'text', text: '<script>alert(1)</script>' }],
          [{ kind: 'text', text: '<img src=x onerror=alert(1)>' }],
        ],
      },
    ])
  })
  it('스트리밍 중간 상태: 표지만 있는 줄·닫히지 않은 굵게는 깜빡이지 않는다', () => {
    for (const partial of ['문장\n#', '문장\n##', '문장\n-', '문장\n**', '문장\n1.', '문장\n--']) {
      expect(parseMarkdown(partial, { streaming: true }).map((x) => x.type)).toEqual(['paragraph'])
    }
    expect(parseMarkdown('### 결').map((x) => x.type)).toEqual(['heading'])
    expect(parseMarkdown('- 항목 **굵')).toEqual([
      { type: 'ul', items: [[{ kind: 'text', text: '항목 **굵' }]] },
    ])
  })
  it('근거 표기와 member 토큰은 글자로 보존된다', () => {
    const b = parseMarkdown('**담당 {{member:11111111-1111-1111-1111-111111111111}}** [목표 T-SDLA]')
    const l = (b[0] as { lines: { text: string }[][] }).lines[0]
    expect(l[0]).toEqual({ kind: 'bold', text: '담당 {{member:11111111-1111-1111-1111-111111111111}}' })
    expect(l[1]).toEqual({ kind: 'text', text: ' [목표 T-SDLA]' })
  })
})
