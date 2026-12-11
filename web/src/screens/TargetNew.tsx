import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import {
  createTarget,
  getSchemeRules,
  listProducts,
  listProfiles,
  listTargets,
} from '../api/endpoints'
import { ErrorAlert, Field, Loading, SCHEME_LABEL, useAction } from '../components/common'
import { paths } from '../lib/routes'
import { useQuery } from '../lib/useQuery'

export default function TargetNew() {
  const navigate = useNavigate()
  const products = useQuery('products', listProducts)
  const profiles = useQuery('profiles', listProfiles)
  const targets = useQuery('targets', listTargets)
  const rules = useQuery('scheme-rules', getSchemeRules)
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [product, setProduct] = useState('')
  const [profileId, setProfileId] = useState('')
  const [scheme, setScheme] = useState('IECEE_CB')
  const [prereq, setPrereq] = useState('')
  const [level, setLevel] = useState('')
  const [certBody, setCertBody] = useState('')
  const { busy, error, setError, run } = useAction()

  const baselines =
    profiles.data?.items.filter((p) => p.kind === 'cert_baseline' && p.published_at) ?? []
  // 선행 목표 후보: 4-1 개발 프로세스 목표
  const processTargets = targets.data?.items.filter((t) => t.standard === 'IEC62443-4-1') ?? []
  const rule = rules.data?.rules[scheme]

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!profileId) {
      setError(new Error('기준선을 선택하세요'))
      return
    }
    const res = await run(() =>
      createTarget({
        code: code.trim(),
        name: name.trim() || null,
        product: product || null,
        profile_id: profileId,
        scheme,
        target_level: level ? Number(level) : null,
        cert_body: certBody.trim() || null,
        prerequisite: prereq || null,
      }),
    )
    if (res) void navigate(paths.target(res.target_code))
  }

  return (
    <section aria-labelledby="tn-title" className="card narrow">
      <h1 id="tn-title">인증 목표 만들기</h1>
      <ErrorAlert error={products.error ?? profiles.error ?? targets.error ?? rules.error} />
      {(products.loading || profiles.loading) && <Loading />}
      <form onSubmit={submit} className="form">
        <Field label="목표 코드">
          <input value={code} onChange={(e) => setCode(e.target.value)} required />
        </Field>
        <Field label="목표 이름(비우면 코드)">
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="제품(4-1 개발 수명주기 목표는 비워 둠)">
          <select value={product} onChange={(e) => setProduct(e.target.value)}>
            <option value="">제품 없음</option>
            {products.data?.items.map((p) => (
              <option key={p.product_id} value={p.product_code}>
                {p.product_code} · {p.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="기준선">
          <select value={profileId} onChange={(e) => setProfileId(e.target.value)}>
            <option value="">선택하세요</option>
            {baselines.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.version}, 요구사항 {p.control_count}개)
              </option>
            ))}
          </select>
        </Field>
        <Field label="인증 방식">
          <select value={scheme} onChange={(e) => setScheme(e.target.value)}>
            {Object.entries(SCHEME_LABEL).map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </Field>
        {rule && (
          <p className="muted">
            인증 방식 규칙: {rule.note}
            {rule.scope_exclusion ? ' (범위 축소 제외 가능)' : ' (범위 축소 제외 불가)'}. 규칙 확인일{' '}
            {rules.data?.checked_on}
          </p>
        )}
        <Field label="선행 4-1 목표(4-2·3-3 목표만)">
          <select value={prereq} onChange={(e) => setPrereq(e.target.value)}>
            <option value="">없음</option>
            {processTargets.map((t) => (
              <option key={t.target_id} value={t.target_code}>
                {t.target_code} · {SCHEME_LABEL[t.scheme] ?? t.scheme}
              </option>
            ))}
          </select>
        </Field>
        {rule?.prerequisite_scheme && (
          <p className="muted">
            선행 목표에 필요한 인증 방식: {SCHEME_LABEL[rule.prerequisite_scheme] ?? rule.prerequisite_scheme}. 두 인증은
            동시에 진행할 수 있습니다.
          </p>
        )}
        {rule && !rule.prerequisite_scheme && rule.prerequisite_required && (
          <p className="muted">
            4-2·3-3 목표에는 선행 4-1 목표가 필요합니다(인증 방식 무관). 두 인증은 동시에 진행할 수 있습니다.
            {rule.process_min_level ? ` 4-1 목표의 최소 성숙도: ${rule.process_min_level}.` : ''}
            {rule.validity_years_max && rule.surveillance_months
              ? ` 인증서는 최대 약 ${rule.validity_years_max}년, 사후 심사는 ${rule.surveillance_months}개월마다입니다.`
              : ''}
          </p>
        )}
        <Field label="목표 수준(SL·ML, 비우면 기준선 값)">
          <select value={level} onChange={(e) => setLevel(e.target.value)}>
            <option value="">기준선 값</option>
            {[1, 2, 3, 4].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </Field>
        <Field label="인증기관">
          <input value={certBody} onChange={(e) => setCertBody(e.target.value)} />
        </Field>
        <ErrorAlert error={error} />
        <button type="submit" disabled={busy}>
          목표 만들기
        </button>
      </form>
    </section>
  )
}
