/**
 * 코파일럿 답변용 제한 마크다운 파서. 모델 출력은 신뢰할 수 없는 입력이므로
 * HTML을 만들지 않고, 화면 쪽에서 React 요소로만 조립할 수 있는 구조(블록·인라인)만 돌려준다.
 * 지원: 머리표(#~######, 4단계 모양), 굵게(**), 인라인 코드(`), 순서 없는 목록(-, *), 번호 목록(1.), 문단·줄바꿈, 구분선.
 * 표 문법 줄(`| a | b |`)은 구분 줄을 버리고 각 행을 "a · b" 목록 항목으로 푼다(첫 행은 머리글로 굵게). 진짜 표는 그리지 않는다.
 * 그 밖(링크·이미지·인용·코드 블록·HTML)은 글자 그대로 둔다.
 * 스트리밍 중 델타마다 다시 파싱하므로 정규식은 역추적이 폭주하지 않는 꼴만 쓴다.
 */
export type Inline = { kind: 'text' | 'bold' | 'code'; text: string }

export type Block =
  | { type: 'heading'; level: 1 | 2 | 3 | 4; inlines: Inline[] }
  | { type: 'paragraph'; lines: Inline[][] }
  | { type: 'ul'; items: Inline[][] }
  | { type: 'ol'; start: number; numbers: number[]; items: Inline[][] }
  | { type: 'hr' }

/** 이보다 긴 줄은 마크다운으로 해석하지 않고 평문으로 둔다(정규식 폭주·화면 멈춤 방어) */
export const MAX_MARKDOWN_LINE = 5000

const INLINE_RE = /\*\*((?:(?!\*\*)[^\n])+?)\*\*|`([^`\n]+)`/g

/** 닫힌 `**…**`·`` `…` ``만 강조한다. 닫히지 않은 표기는 평문으로 둔다(스트리밍 중간 상태). */
export function parseInline(text: string): Inline[] {
  if (text.length > MAX_MARKDOWN_LINE) return [{ kind: 'text', text }]
  const out: Inline[] = []
  let last = 0
  for (const m of text.matchAll(INLINE_RE)) {
    const idx = m.index ?? 0
    if (idx > last) out.push({ kind: 'text', text: text.slice(last, idx) })
    // `**  **`처럼 공백뿐인 강조는 강조로 보지 않는다
    if (m[1] !== undefined && m[1].trim() === '') out.push({ kind: 'text', text: m[0] })
    else if (m[1] !== undefined) out.push({ kind: 'bold', text: m[1] })
    else out.push({ kind: 'code', text: m[2] })
    last = idx + m[0].length
  }
  if (last < text.length) out.push({ kind: 'text', text: text.slice(last) })
  return out
}

// 끝부분 정리는 정규식이 아니라 문자열 연산으로 한다(게으른 수량자 뒤 선택 반복은 역추적이 폭주한다)
const HEADING_RE = /^ {0,3}(#{1,6})[ \t]+(.*)$/
const HEADING_EMPTY_RE = /^ {0,3}#{1,6}[ \t]*$/
const UL_RE = /^[ \t]*[-*][ \t]+(.*)$/
const OL_RE = /^[ \t]*(\d{1,3})[.)][ \t]+(.*)$/
const HR_RE = /^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$/
/** 아직 완성되지 않은 표지(`-`, `*`, `**`, `1.`, `--`)만 있는 줄: 스트리밍 중인 답의 마지막 줄에만 생략한다 */
const MARKER_ONLY_RE = /^[ \t]*(?:[-*_]{1,2}|\d{1,3}[.)])[ \t]*$/

/** 표 문법 줄 분해: `|`로 시작하는 줄. 셀 글자 배열(앞뒤 `|` 제외)을 돌려준다 */
function tableCells(line: string): string[] | null {
  const t = line.trim()
  if (!t.startsWith('|')) return null
  const parts = t.split('|').map((c) => c.trim())
  parts.shift()
  if (parts.length && parts[parts.length - 1] === '') parts.pop()
  return parts
}

function isSeparatorRow(cells: string[]): boolean {
  return cells.length > 0 && cells.every((c) => /^:?-+:?$/.test(c))
}

/** 제목 끝의 닫는 `#` 열(`## 제목 ##`)을 떼어 낸다 */
function stripClosingHashes(text: string): string {
  const t = text.trimEnd()
  let end = t.length
  while (end > 0 && t[end - 1] === '#') end--
  if (end < t.length && (end === 0 || t[end - 1] === ' ' || t[end - 1] === '\t')) {
    return t.slice(0, end).trimEnd()
  }
  return t
}

export interface ParseOptions {
  /** 답이 아직 스트리밍 중이면 true: 마지막 줄의 미완성 표지를 숨긴다 */
  streaming?: boolean
}

export function parseMarkdown(src: string, opts: ParseOptions = {}): Block[] {
  const blocks: Block[] = []
  const lines = src.replace(/\r\n?/g, '\n').split('\n')
  let para: Inline[][] = []
  const flushPara = () => {
    if (para.length) blocks.push({ type: 'paragraph', lines: para })
    para = []
  }
  for (let li = 0; li < lines.length; li++) {
    const line = lines[li]
    const isLast = li === lines.length - 1
    if (line.trim() === '') {
      flushPara()
      continue
    }
    if (line.length > MAX_MARKDOWN_LINE) {
      para.push([{ kind: 'text', text: line }])
      continue
    }
    const cells = tableCells(line)
    if (cells) {
      flushPara()
      if (isSeparatorRow(cells)) {
        // 구분 줄은 버리고, 바로 앞 행(머리글)을 굵게 한다
        const prev = blocks[blocks.length - 1]
        if (prev?.type === 'ul' && prev.items.length > 0) {
          const last = prev.items.length - 1
          prev.items[last] = prev.items[last].map((s) => (s.kind === 'text' ? { ...s, kind: 'bold' as const } : s))
        }
        continue
      }
      const nonEmpty = cells.filter((c) => c !== '')
      if (nonEmpty.length === 0) continue
      const item: Inline[] = []
      nonEmpty.forEach((c, k) => {
        if (k > 0) item.push({ kind: 'text', text: ' · ' })
        item.push(...parseInline(c))
      })
      const prev = blocks[blocks.length - 1]
      if (prev?.type === 'ul') prev.items.push(item)
      else blocks.push({ type: 'ul', items: [item] })
      continue
    }
    if (HR_RE.test(line)) {
      flushPara()
      if (blocks[blocks.length - 1]?.type !== 'hr') blocks.push({ type: 'hr' })
      continue
    }
    if (HEADING_EMPTY_RE.test(line) || (opts.streaming && isLast && MARKER_ONLY_RE.test(line))) {
      flushPara()
      continue
    }
    const h = HEADING_RE.exec(line)
    if (h) {
      flushPara()
      const title = stripClosingHashes(h[2])
      if (title !== '') {
        blocks.push({
          type: 'heading',
          level: Math.min(h[1].length, 4) as 1 | 2 | 3 | 4,
          inlines: parseInline(title),
        })
      }
      continue
    }
    const ul = UL_RE.exec(line)
    if (ul) {
      flushPara()
      if (ul[1].trim() === '') continue
      const prev = blocks[blocks.length - 1]
      const item = parseInline(ul[1])
      if (prev?.type === 'ul') prev.items.push(item)
      else blocks.push({ type: 'ul', items: [item] })
      continue
    }
    const ol = OL_RE.exec(line)
    if (ol) {
      flushPara()
      const prev = blocks[blocks.length - 1]
      const item = parseInline(ol[2])
      const n = Number(ol[1])
      if (prev?.type === 'ol') {
        prev.items.push(item)
        prev.numbers.push(n)
      } else blocks.push({ type: 'ol', start: n, numbers: [n], items: [item] })
      continue
    }
    para.push(parseInline(line))
  }
  flushPara()
  return blocks
}
