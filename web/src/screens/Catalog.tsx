import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { searchCatalog, SearchUnavailableError, type SearchHit } from '../api/search'
import { ErrorAlert, Field, useAction } from '../components/common'
import { paths } from '../lib/routes'

export default function Catalog() {
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<SearchHit[] | null>(null)
  const [unavailable, setUnavailable] = useState(false)
  const [code, setCode] = useState('')
  const { busy, error, setError, run } = useAction()

  async function search(e: FormEvent) {
    e.preventDefault()
    const query = q.trim()
    if (!query) {
      setError(new Error('검색어를 입력하세요'))
      return
    }
    setUnavailable(false)
    setHits(null)
    try {
      const res = await run(async () => {
        try {
          return await searchCatalog(query)
        } catch (err) {
          if (err instanceof SearchUnavailableError) {
            setUnavailable(true)
            return null
          }
          throw err
        }
      })
      if (res) setHits(res)
    } finally {
      /* run이 오류를 보관한다 */
    }
  }

  return (
    <section aria-labelledby="cat-title">
      <h1 id="cat-title">카탈로그</h1>
      <form onSubmit={search} role="search" className="form">
        <Field label="요구사항 검색">
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} />
        </Field>
        <button type="submit" disabled={busy}>
          검색
        </button>
      </form>
      <ErrorAlert error={error} />
      {unavailable && (
        <p role="alert" className="alert">
          검색을 사용할 수 없습니다
        </p>
      )}
      {hits && hits.length === 0 && <p>검색 결과가 없습니다.</p>}
      {hits && hits.length > 0 && (
        <ul>
          {hits.map((h) => (
            <li key={`${h.catalog}-${h.control_code}`}>
              <Link
                to={`${paths.control(h.control_code)}${h.catalog ? `?catalog=${encodeURIComponent(h.catalog)}` : ''}`}
              >
                {h.control_code}
              </Link>{' '}
              {h.title_ko} <span className="muted small">{h.catalog}</span>
            </li>
          ))}
        </ul>
      )}
      <form
        className="form"
        onSubmit={(e) => {
          e.preventDefault()
          if (code.trim()) void navigate(paths.control(code.trim()))
        }}
      >
        <Field label="요구사항 코드로 바로 열기">
          <input value={code} onChange={(e) => setCode(e.target.value)} />
        </Field>
        <button type="submit">열기</button>
      </form>
    </section>
  )
}
