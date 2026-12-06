import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockApi, resetApiState } from '../test-utils'
import { ApiRequestError } from './client'
import { parseSearchResponse, searchCatalog, SearchUnavailableError } from './search'

beforeEach(() => resetApiState())
afterEach(() => vi.unstubAllGlobals())

describe('카탈로그 검색 어댑터', () => {
  it('items와 results 두 형태를 모두 받는다', () => {
    const a = parseSearchResponse({ items: [{ control_code: 'SR-1', catalog: 'c', title_ko: '제목', score: 0.5 }] })
    const b = parseSearchResponse({ results: [{ control_code: 'SR-1' }] })
    expect(a[0]).toEqual({ control_code: 'SR-1', catalog: 'c', title_ko: '제목', score: 0.5 })
    expect(b[0].control_code).toBe('SR-1')
    expect(parseSearchResponse(null)).toEqual([])
    expect(parseSearchResponse({ items: [{ nope: 1 }] })).toEqual([])
  })

  it.each([404, 501, 503])('상태 %i이면 "검색을 사용할 수 없습니다" 오류로 바꾼다', async (status) => {
    mockApi({ 'GET /api/v1/catalog/search': { status, body: { code: 'x', message: 'x', request_id: 'r' } } })
    const err = await searchCatalog('키').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(SearchUnavailableError)
    expect((err as Error).message).toBe('검색을 사용할 수 없습니다')
  })

  it('그 밖의 오류는 그대로 던진다', async () => {
    mockApi({ 'GET /api/v1/catalog/search': { status: 500, body: { code: 'internal', message: '실패', request_id: 'r' } } })
    await expect(searchCatalog('키')).rejects.toBeInstanceOf(ApiRequestError)
  })

  it('검색어를 q로 보낸다', async () => {
    const { calls } = mockApi({ 'GET /api/v1/catalog/search': { body: { items: [] } } })
    await searchCatalog('abc')
    expect(calls[0].path).toBe('/api/v1/catalog/search?q=abc')
  })
})
