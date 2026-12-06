import { Fragment, type ReactNode } from 'react'
import { parseMarkdown, type Inline } from '../../lib/answerMarkdown'
import { replaceMemberTokens, useMembers, type MemberNames } from '../../lib/members'

function renderInlines(inlines: Inline[], names: MemberNames): ReactNode[] {
  return inlines.map((s, i) => {
    // 구성원 이름은 화면에서만 치환한다(절대 규칙 5)
    const text = replaceMemberTokens(s.text, names)
    if (s.kind === 'bold') return <strong key={i}>{text}</strong>
    if (s.kind === 'code') return <code key={i}>{text}</code>
    return <Fragment key={i}>{text}</Fragment>
  })
}

/** 답변 본문. 제한된 마크다운을 React 요소로만 그린다(원시 HTML은 글자 그대로). */
export function AnswerMarkdown({ text, streaming = false }: { text: string; streaming?: boolean }) {
  const { names } = useMembers()
  const blocks = parseMarkdown(text, { streaming })
  return (
    <div className="answer">
      {blocks.map((b, i) => {
        switch (b.type) {
          case 'heading':
            return (
              // 소제목은 heading 역할로 만들지 않는다(페이지 heading 구조에 모델 출력이 섞이지 않게)
              <p key={i} className={`answer__h answer__h--${b.level}`}>
                <strong>{renderInlines(b.inlines, names)}</strong>
              </p>
            )
          case 'paragraph':
            return (
              <p key={i}>
                {b.lines.map((l, j) => (
                  <Fragment key={j}>
                    {j > 0 && <br />}
                    {renderInlines(l, names)}
                  </Fragment>
                ))}
              </p>
            )
          case 'ul':
            return (
              <ul key={i}>
                {b.items.map((it, j) => (
                  <li key={j}>{renderInlines(it, names)}</li>
                ))}
              </ul>
            )
          case 'ol':
            return (
              <ol key={i} start={b.start}>
                {b.items.map((it, j) => (
                  <li key={j} value={b.numbers[j]}>
                    {renderInlines(it, names)}
                  </li>
                ))}
              </ol>
            )
          case 'hr':
            return <hr key={i} />
        }
      })}
    </div>
  )
}
