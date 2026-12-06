import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { AnswerMarkdown } from './AnswerMarkdown'

const FR1 = '### 결론\nFR 1 갭이 **2건** 있습니다.\n\n- FR 1.1 미충족\n- FR 1.2 증적 없음\n\n조회 근거(자동):\n[목표 T-SDLA]'

describe('AnswerMarkdown', () => {
  it('머리표+굵게+목록 혼합 답', () => {
    const { container } = render(<AnswerMarkdown text={FR1} />)
    expect(container.innerHTML).toMatchInlineSnapshot(
      `"<div class="answer"><p class="answer__h answer__h--3"><strong>결론</strong></p><p>FR 1 갭이 <strong>2건</strong> 있습니다.</p><ul><li>FR 1.1 미충족</li><li>FR 1.2 증적 없음</li></ul><p>조회 근거(자동):<br>[목표 T-SDLA]</p></div>"`,
    )
    expect(container.textContent).not.toMatch(/###|\*\*/)
  })
  it('평문 답', () => {
    const { container } = render(<AnswerMarkdown text="진행률은 38.3%입니다." />)
    expect(container.innerHTML).toBe('<div class="answer"><p>진행률은 38.3%입니다.</p></div>')
  })
  it('HTML이 섞인 답은 글자로만 보인다', () => {
    const { container } = render(<AnswerMarkdown text={'**주의** <script>alert(1)</script>\n<img src=x onerror=alert(1)>'} />)
    expect(container.querySelector('script, img')).toBeNull()
    expect(container.textContent).toContain('<script>alert(1)</script>')
    expect(container.textContent).toContain('<img src=x onerror=alert(1)>')
    expect(container.innerHTML).toContain('&lt;script&gt;')
  })
})
