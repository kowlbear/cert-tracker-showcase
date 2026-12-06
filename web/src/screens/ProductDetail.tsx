import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { getProduct, listTargets, setProductCraClass } from '../api/endpoints'
import type { Product } from '../api/types'
import {
  CRA_CLASS_LABEL,
  ErrorAlert,
  Loading,
  Pct,
  PRODUCT_TYPE_LABEL,
  useAction,
} from '../components/common'
import { MemberName } from '../lib/members'
import { paths } from '../lib/routes'
import { useSession } from '../lib/session'
import { useQuery } from '../lib/useQuery'

/** 유럽 사이버복원력법(CRA) 제품 분류 판정. 분류를 정하면 근거가 필요하다(ADR-016). admin만. */
function CraClassForm({ product, onSaved }: { product: Product; onSaved: () => void }) {
  const [value, setValue] = useState(product.cra_class ?? '')
  const [basis, setBasis] = useState(product.cra_class_basis ?? '')
  const { busy, error, setError, run } = useAction()

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (value && !basis.trim()) {
      setError(new Error('판정 근거를 입력하세요'))
      return
    }
    const res = await run(() => setProductCraClass(product.product_code, value || null, basis.trim()))
    if (res) onSaved()
  }

  return (
    <form onSubmit={submit} className="form" aria-label="CRA 제품 분류 판정">
      <label className="field">
        <span>CRA 제품 분류</span>
        <select value={value} onChange={(e) => setValue(e.target.value)}>
          <option value="">미판정</option>
          {Object.entries(CRA_CLASS_LABEL).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        <span>판정 근거(분류를 정하면 필수)</span>
        <textarea value={basis} onChange={(e) => setBasis(e.target.value)} rows={2} />
      </label>
      <ErrorAlert error={error} />
      <button type="submit" disabled={busy}>
        분류 저장
      </button>
    </form>
  )
}

export default function ProductDetail() {
  const { productCode = '' } = useParams()
  const product = useQuery(`product:${productCode}`, () => getProduct(productCode))
  const targets = useQuery('targets', listTargets)
  const { canOrg } = useSession()
  const mine = targets.data?.items.filter((t) => t.product_code === productCode) ?? []
  const p = product.data

  return (
    <section aria-labelledby="pd-title">
      <h1 id="pd-title">제품 {productCode}</h1>
      <ErrorAlert error={product.error ?? targets.error} />
      {product.loading && <Loading />}
      {p && (
        <dl className="kv">
          <dt>이름</dt>
          <dd>{p.name}</dd>
          <dt>유형</dt>
          <dd>{PRODUCT_TYPE_LABEL[p.type] ?? p.type}</dd>
          <dt>구성요소 유형</dt>
          <dd>{p.component_type ?? '-'}</dd>
          <dt>CRA 제품 분류</dt>
          <dd>
            {p.cra_class ? (CRA_CLASS_LABEL[p.cra_class] ?? p.cra_class) : '미판정'}
            {p.cra_class_decided_by && (
              <>
                {' '}
                · 판정 <MemberName id={p.cra_class_decided_by} />{' '}
                {p.cra_class_decided_at?.slice(0, 10)}
              </>
            )}
          </dd>
          <dt>판정 근거</dt>
          <dd>{p.cra_class_basis ?? '-'}</dd>
          <dt>메모</dt>
          <dd>{p.notes ?? '-'}</dd>
        </dl>
      )}
      {p && canOrg('admin') && (
        <CraClassForm key={`${p.cra_class}-${p.cra_class_decided_at}`} product={p} onSaved={product.reload} />
      )}
      <h2>이 제품의 인증 목표</h2>
      {mine.length === 0 ? (
        <p>연결된 인증 목표가 없습니다.</p>
      ) : (
        <ul>
          {mine.map((t) => (
            <li key={t.target_id}>
              <Link to={paths.target(t.target_code)}>{t.target_code}</Link> · 진척{' '}
              <Pct value={t.progress_pct} /> · 갭 {t.gap_count}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
