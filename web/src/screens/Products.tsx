import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { createProduct, importProducts, listProducts } from '../api/endpoints'
import type { ProductImportReport } from '../api/types'
import { ErrorAlert, Field, Loading, PRODUCT_TYPE_LABEL, useAction } from '../components/common'
import { paths } from '../lib/routes'
import { useSession } from '../lib/session'
import { useQuery } from '../lib/useQuery'

export default function Products() {
  const { canOrg } = useSession()
  const list = useQuery('products', listProducts)

  return (
    <section aria-labelledby="prod-title">
      <h1 id="prod-title">제품</h1>
      <ErrorAlert error={list.error} />
      {list.loading && <Loading />}
      {list.data &&
        (list.data.items.length === 0 ? (
          <p>등록된 제품이 없습니다.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">코드</th>
                  <th scope="col">이름</th>
                  <th scope="col">유형</th>
                  <th scope="col">구성요소(SAR·EDR·HDR·NDR)</th>
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((p) => (
                  <tr key={p.product_id}>
                    <th scope="row">
                      <Link to={paths.product(p.product_code)}>{p.product_code}</Link>
                    </th>
                    <td>{p.name}</td>
                    <td>{PRODUCT_TYPE_LABEL[p.type] ?? p.type}</td>
                    <td>{p.component_type ?? '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      {canOrg('admin') && (
        <>
          <ProductForm onDone={list.reload} />
          <ProductCsv onDone={list.reload} />
        </>
      )}
    </section>
  )
}

function ProductForm({ onDone }: { onDone: () => void }) {
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [type, setType] = useState('digital_product')
  const [component, setComponent] = useState('')
  const [notes, setNotes] = useState('')
  const [saved, setSaved] = useState('')
  const { busy, error, run } = useAction()

  async function submit(e: FormEvent) {
    e.preventDefault()
    const res = await run(() =>
      createProduct({
        code: code.trim(),
        name: name.trim(),
        type,
        component_type: component || null,
        notes: notes.trim() || null,
      }),
    )
    if (res) {
      setSaved(`제품 ${res.product_code}을(를) 등록했습니다`)
      setCode('')
      setName('')
      setNotes('')
      onDone()
    }
  }

  return (
    <form onSubmit={submit} className="card form" aria-labelledby="prod-new">
      <h2 id="prod-new">제품 직접 등록</h2>
      <Field label="제품 코드">
        <input value={code} onChange={(e) => setCode(e.target.value)} required />
      </Field>
      <Field label="제품 이름">
        <input value={name} onChange={(e) => setName(e.target.value)} required />
      </Field>
      <Field label="유형">
        <select value={type} onChange={(e) => setType(e.target.value)}>
          {Object.entries(PRODUCT_TYPE_LABEL).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </select>
      </Field>
      <Field label="구성요소 유형">
        <select value={component} onChange={(e) => setComponent(e.target.value)}>
          <option value="">해당 없음</option>
          {['SAR', 'EDR', 'HDR', 'NDR'].map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
      </Field>
      <Field label="메모">
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} />
      </Field>
      <ErrorAlert error={error} />
      {saved && <p role="status">{saved}</p>}
      <button type="submit" disabled={busy}>
        등록
      </button>
    </form>
  )
}

function ProductCsv({ onDone }: { onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [report, setReport] = useState<ProductImportReport | null>(null)
  const { busy, error, setError, run } = useAction()

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!file) {
      setError(new Error('CSV 파일을 선택하세요'))
      return
    }
    const res = await run(() => importProducts(file))
    if (res) {
      setReport(res)
      onDone()
    }
  }

  return (
    <form onSubmit={submit} className="card form" aria-labelledby="prod-csv">
      <h2 id="prod-csv">제품 CSV 가져오기</h2>
      <p className="muted">
        컬럼: code, name, type(digital_product·packaging·process), component_type, cra_class, notes.
        같은 파일을 다시 올려도 중복 등록되지 않습니다.
      </p>
      <Field label="CSV 파일">
        <input type="file" accept=".csv,text/csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </Field>
      <ErrorAlert error={error} />
      <button type="submit" disabled={busy}>
        가져오기
      </button>
      {report && (
        <div role="status">
          <p>
            전체 {report.total}행 중 {report.created}행 등록, {report.failed}행 오류
            {report.replayed ? ' (이전에 처리한 파일의 결과입니다)' : ''}
          </p>
          {report.errors.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">행</th>
                    <th scope="col">코드</th>
                    <th scope="col">오류</th>
                  </tr>
                </thead>
                <tbody>
                  {report.errors.map((r) => (
                    <tr key={r.row_no}>
                      <td>{r.row_no}</td>
                      <td>{r.code}</td>
                      <td>{r.error}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </form>
  )
}
