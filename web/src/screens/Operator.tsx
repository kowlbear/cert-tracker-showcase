import { useState, type FormEvent } from 'react'
import { importCatalog, listProfiles, publishProfile } from '../api/endpoints'
import { ErrorAlert, Field, Loading, useAction } from '../components/common'
import { useQuery } from '../lib/useQuery'

/** 운영자(operator) 화면: 카탈로그 CSV 적재, 기준선 조회·게시. */
export default function Operator() {
  const profiles = useQuery('profiles', listProfiles)
  return (
    <section aria-labelledby="op-title">
      <h1 id="op-title">운영자</h1>
      <CatalogImport />
      <h2>기준선</h2>
      <ErrorAlert error={profiles.error} />
      {profiles.loading && <Loading />}
      {profiles.data && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">이름</th>
                <th scope="col">표준</th>
                <th scope="col">종류</th>
                <th scope="col">버전</th>
                <th scope="col">수준</th>
                <th scope="col">요구사항 수</th>
                <th scope="col">게시일</th>
              </tr>
            </thead>
            <tbody>
              {profiles.data.items.map((p) => (
                <tr key={p.id}>
                  <th scope="row">{p.name}</th>
                  <td>{p.standard}</td>
                  <td>{p.kind === 'cert_baseline' ? '인증 기준선' : '역할 템플릿'}</td>
                  <td>{p.version}</td>
                  <td>{p.target_level ?? '-'}</td>
                  <td>{p.control_count}</td>
                  <td>{p.published_at ?? '미게시'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <PublishForm
        sources={profiles.data?.items.map((p) => ({ id: p.id, label: `${p.name} ${p.version}` })) ?? []}
        onDone={profiles.reload}
      />
    </section>
  )
}

function CatalogImport() {
  const [source, setSource] = useState('')
  const [version, setVersion] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [result, setResult] = useState('')
  const { busy, error, setError, run } = useAction()

  async function submit(e: FormEvent) {
    e.preventDefault()
    setResult('')
    if (!file) {
      setError(new Error('CSV 파일을 선택하세요'))
      return
    }
    const res = await run(() => importCatalog(source.trim(), version.trim(), file))
    if (res) {
      setResult(
        `${res.catalog} ${res.version}: 전체 ${res.total}행, 신규 ${res.created}건, 갱신 ${res.updated}건`,
      )
    }
  }

  return (
    <form onSubmit={submit} className="card form" aria-labelledby="ci-title">
      <h2 id="ci-title">카탈로그 CSV 적재</h2>
      <p className="muted">
        자체 요약 컬럼만 받습니다(표준 본문 컬럼은 파일째 거부됩니다). 틀린 행이 있으면 아무것도 저장하지 않습니다.
      </p>
      <Field label="카탈로그 출처(source)">
        <input value={source} onChange={(e) => setSource(e.target.value)} required />
      </Field>
      <Field label="버전">
        <input value={version} onChange={(e) => setVersion(e.target.value)} required />
      </Field>
      <Field label="CSV 파일">
        <input type="file" accept=".csv,text/csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </Field>
      <ErrorAlert error={error} />
      {result && <p role="status">{result}</p>}
      <button type="submit" disabled={busy}>
        적재
      </button>
    </form>
  )
}

function PublishForm({
  sources,
  onDone,
}: {
  sources: { id: string; label: string }[]
  onDone: () => void
}) {
  const [name, setName] = useState('')
  const [version, setVersion] = useState('')
  const [standard, setStandard] = useState('')
  const [level, setLevel] = useState('')
  const [kind, setKind] = useState('cert_baseline')
  const [sourceId, setSourceId] = useState('')
  const [codes, setCodes] = useState('')
  const [publish, setPublish] = useState(true)
  const [result, setResult] = useState('')
  const { busy, error, run } = useAction()

  async function submit(e: FormEvent) {
    e.preventDefault()
    setResult('')
    const items = codes
      .split(/[\s,]+/)
      .filter(Boolean)
      .map((control_code) => ({ control_code }))
    const res = await run(() =>
      publishProfile({
        name: name.trim(),
        kind,
        standard: standard.trim(),
        target_level: level ? Number(level) : null,
        version: version.trim(),
        source_profile_id: sourceId || null,
        items,
        publish,
      }),
    )
    if (res) {
      setResult(`${res.name} ${res.version}을(를) ${res.published_at ? '게시' : '초안으로 저장'}했습니다 (요구사항 ${res.control_count}개)`)
      onDone()
    }
  }

  return (
    <form onSubmit={submit} className="card form" aria-labelledby="pp-title">
      <h2 id="pp-title">기준선 새 버전 게시</h2>
      <Field label="이름">
        <input value={name} onChange={(e) => setName(e.target.value)} required />
      </Field>
      <Field label="버전">
        <input value={version} onChange={(e) => setVersion(e.target.value)} required />
      </Field>
      <Field label="표준(카탈로그 source)">
        <input value={standard} onChange={(e) => setStandard(e.target.value)} required />
      </Field>
      <Field label="종류">
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="cert_baseline">인증 기준선</option>
          <option value="role_template">역할 템플릿</option>
        </select>
      </Field>
      <Field label="목표 수준(SL·ML)">
        <select value={level} onChange={(e) => setLevel(e.target.value)}>
          <option value="">없음</option>
          {[1, 2, 3, 4].map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
      </Field>
      <Field label="이전 버전에서 복사(선택)">
        <select value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
          <option value="">복사 안 함</option>
          {sources.map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="추가할 요구사항 코드(공백·쉼표로 구분)">
        <textarea value={codes} onChange={(e) => setCodes(e.target.value)} rows={2} />
      </Field>
      <label className="radio">
        <input type="checkbox" checked={publish} onChange={(e) => setPublish(e.target.checked)} />
        바로 게시
      </label>
      <ErrorAlert error={error} />
      {result && <p role="status">{result}</p>}
      <button type="submit" disabled={busy}>
        게시
      </button>
    </form>
  )
}
