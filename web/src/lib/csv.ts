// 서버 CSV를 화면에서 이름으로 치환해 내려받는 도구. 이름은 메모리에만 있고 파일 저장은 사용자의 내려받기뿐이다.

const UUID_RE = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/
const BOM = String.fromCharCode(0xfeff)

/** 사람 ID가 들어 있는 CSV 열 이름(감사 로그·승인 이력). */
export const MEMBER_COLUMNS = ['actor_member_id', 'uploaded_by']

/** RFC 4180 수준의 파서(따옴표·줄바꿈 포함 칸). 앞의 BOM은 버린다. */
export function parseCsv(text: string): string[][] {
  const src = text.startsWith(BOM) ? text.slice(1) : text
  const rows: string[][] = []
  let row: string[] = []
  let cell = ''
  let quoted = false
  for (let i = 0; i < src.length; i++) {
    const ch = src[i]
    if (quoted) {
      if (ch === '"') {
        if (src[i + 1] === '"') {
          cell += '"'
          i++
        } else quoted = false
      } else cell += ch
    } else if (ch === '"') {
      quoted = true
    } else if (ch === ',') {
      row.push(cell)
      cell = ''
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && src[i + 1] === '\n') i++
      row.push(cell)
      rows.push(row)
      row = []
      cell = ''
    } else cell += ch
  }
  if (cell !== '' || row.length > 0) {
    row.push(cell)
    rows.push(row)
  }
  return rows
}

/** 스프레드시트 수식 주입 방어: = + - @ 탭 CR로 시작하면 ' 를 앞에 붙인다. */
export function neutralizeCell(value: string): string {
  return /^[=+\-@\t\r]/.test(value) ? `'${value}` : value
}

function quote(value: string): string {
  return /[",\r\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value
}

export function serializeCsv(rows: string[][]): string {
  return BOM + rows.map((r) => r.map(quote).join(',')).join('\r\n') + '\r\n'
}

/** member_id 열의 UUID를 이름으로 바꾼다. 모르는 ID는 그대로 둔다. 바꾼 값에도 수식 방어를 다시 적용한다. */
export function replaceMemberColumns(
  csv: string,
  names: ReadonlyMap<string, string>,
  columns: string[] = MEMBER_COLUMNS,
): string {
  const rows = parseCsv(csv)
  if (rows.length === 0) return csv
  const idx = rows[0].map((h, i) => (columns.includes(h) ? i : -1)).filter((i) => i >= 0)
  const out = rows.map((r, n) =>
    n === 0
      ? r
      : r.map((cell, i) => {
          if (!idx.includes(i) || !UUID_RE.test(cell)) return neutralizeCell(cell)
          const name = names.get(cell.toLowerCase())
          return name === undefined ? cell : neutralizeCell(name)
        }),
  )
  return serializeCsv(out)
}

/** Blob을 파일로 저장한다(a[download]). 인라인 스크립트 없이 CSP 안에서 동작한다. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 0)
}
