import { ApiRequestError, apiFetch } from './client'

export interface SearchHit {
  control_code: string
  catalog: string
  title_ko: string
  score: number | null
}

export class SearchUnavailableError extends Error {
  constructor() {
    super('검색을 사용할 수 없습니다')
    this.name = 'SearchUnavailableError'
  }
}

/** 응답 형태가 확정 전이라 파싱을 이 함수 한 곳에 모은다. `{items|results: [...]}`를 받는다. */
export function parseSearchResponse(raw: unknown): SearchHit[] {
  if (typeof raw !== 'object' || raw === null) return []
  const obj = raw as Record<string, unknown>
  const list = Array.isArray(obj.items) ? obj.items : Array.isArray(obj.results) ? obj.results : []
  const hits: SearchHit[] = []
  for (const entry of list) {
    if (typeof entry !== 'object' || entry === null) continue
    const e = entry as Record<string, unknown>
    if (typeof e.control_code !== 'string') continue
    hits.push({
      control_code: e.control_code,
      catalog: typeof e.catalog === 'string' ? e.catalog : '',
      title_ko: typeof e.title_ko === 'string' ? e.title_ko : e.control_code,
      score: typeof e.score === 'number' ? e.score : null,
    })
  }
  return hits
}

/** 404·501·503(엔드포인트 없음·검색 장애)은 SearchUnavailableError로 바꿔 던진다. */
export async function searchCatalog(q: string): Promise<SearchHit[]> {
  try {
    return parseSearchResponse(await apiFetch<unknown>('/catalog/search', { query: { q } }))
  } catch (err) {
    if (
      err instanceof ApiRequestError &&
      (err.status === 404 || err.status === 503 || err.status === 501)
    ) {
      throw new SearchUnavailableError()
    }
    throw err
  }
}
