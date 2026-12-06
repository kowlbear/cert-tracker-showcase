import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { getTarget, getTargetProgress, listTargetControls, patchTarget } from '../api/endpoints'
import type { Target } from '../api/types'
import {
  ErrorAlert,
  Field,
  Loading,
  Pct,
  ProgressBar,
  SCHEME_LABEL,
  STATUS_LABEL,
  statusLabel,
  useAction,
} from '../components/common'
import { MemberName } from '../lib/members'
import { paths } from '../lib/routes'
import { useScreenExtra } from '../lib/screenContext'
import { useSession } from '../lib/session'
import { useQuery } from '../lib/useQuery'

export default function TargetDetail() {
  const { targetCode = '' } = useParams()
  const { canOrg } = useSession()
  const [group, setGroup] = useState('')
  const [gapOnly, setGapOnly] = useState(false)
  const target = useQuery(`target:${targetCode}`, () => getTarget(targetCode))
  const progress = useQuery(`progress:${targetCode}`, () => getTargetProgress(targetCode))
  const controls = useQuery(`controls:${targetCode}:${group}:${gapOnly}`, () =>
    listTargetControls(targetCode, { group: group || undefined, gap: gapOnly }),
  )
  useScreenExtra(target.data?.product_code ? { product_code: target.data.product_code } : {})

  const p = progress.data
  const is41 = p?.matrix.kind === 'ML'
  const groupHeader = is41 ? '실천영역(Practice)' : 'FR(기본 요구사항)'
  const levelKind = p?.matrix.kind ?? 'SL'

  return (
    <section aria-labelledby="td-title">
      <h1 id="td-title">인증 목표 {targetCode}</h1>
      <ErrorAlert error={target.error ?? progress.error ?? controls.error} />
      {(target.loading || progress.loading) && <Loading />}

      {target.data && p && (
        <>
          <p>{target.data.name}</p>
          <dl className="kv">
            <dt>표준</dt>
            <dd>IEC 62443-{target.data.standard_label}</dd>
            <dt>인증 방식</dt>
            <dd>{SCHEME_LABEL[target.data.scheme] ?? target.data.scheme}</dd>
            <dt>제품</dt>
            <dd>
              {target.data.product_code ? (
                <Link to={paths.product(target.data.product_code)}>{target.data.product_code}</Link>
              ) : (
                '-'
              )}
            </dd>
            <dt>선행 4-1 목표</dt>
            <dd>
              {target.data.prerequisite_target_code ? (
                <Link to={paths.target(target.data.prerequisite_target_code)}>
                  {target.data.prerequisite_target_code}
                </Link>
              ) : (
                '-'
              )}
            </dd>
            <dt>목표 {levelKind}</dt>
            <dd>{target.data.target_level ?? '-'}</dd>
            <dt>진척</dt>
            <dd>
              <Pct value={p.progress_pct} /> ({p.done}/{p.total})
            </dd>
            <dt>갭(Gap)</dt>
            <dd>{p.gap_count}</dd>
          </dl>

          {target.data.rule_issues && target.data.rule_issues.length > 0 && (
            <div role="note" className="notice-warn">
              <p>
                <strong>규칙 불일치:</strong> 이 목표는 지금의 인증 방식 규칙에 맞지 않습니다. 기존 데이터는 그대로
                두었습니다. 인증 방식이나 선행 목표를 확인하세요.
              </p>
              <ul>
                {target.data.rule_issues.map((i) => (
                  <li key={i.code + i.message}>{i.message}</li>
                ))}
              </ul>
            </div>
          )}

          <CertForm key={target.data.target_id} target={target.data} editable={canOrg('admin')} onSaved={target.reload} />

          <h2>{is41 ? '실천영역별 진척' : 'FR별 진척'}</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">{groupHeader}</th>
                  <th scope="col">진척</th>
                  <th scope="col">완료/전체</th>
                  <th scope="col">제외</th>
                </tr>
              </thead>
              <tbody>
                {p.groups.map((g) => (
                  <tr key={g.group_code}>
                    <th scope="row">
                      {g.group_code} {g.group_name}
                    </th>
                    <td>
                      <Pct value={g.progress_pct} />
                      <ProgressBar value={g.progress_pct} label={`${g.group_code} 진척`} />
                    </td>
                    <td>
                      {g.done}/{g.total}
                    </td>
                    <td>{g.excluded}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h2>{is41 ? 'ML(성숙도 수준) 갭 매트릭스' : 'SL(보안 수준) 갭 매트릭스'}</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">{groupHeader}</th>
                  <th scope="col">목표 {levelKind}</th>
                  <th scope="col">달성 {levelKind}</th>
                  <th scope="col">차이</th>
                </tr>
              </thead>
              <tbody>
                {p.matrix.rows.map((r) => {
                  const short =
                    r.level_target !== null &&
                    r.level_achieved !== null &&
                    r.level_achieved < r.level_target
                  const unknown = r.level_target === null || r.level_achieved === null
                  return (
                    <tr key={r.group_code} className={short ? 'row-gap' : undefined}>
                      <th scope="row">
                        {r.group_code} {r.group_name}
                      </th>
                      <td>{r.level_target ?? '-'}</td>
                      <td>{r.level_achieved ?? '-'}</td>
                      <td>{unknown ? '-' : short ? '부족' : '충족'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <h2>요구사항</h2>
          <div className="filters">
            <Field label="그룹">
              <select value={group} onChange={(e) => setGroup(e.target.value)}>
                <option value="">전체</option>
                {p.groups.map((g) => (
                  <option key={g.group_code} value={g.group_code}>
                    {g.group_code} {g.group_name}
                  </option>
                ))}
              </select>
            </Field>
            <label className="radio">
              <input type="checkbox" checked={gapOnly} onChange={(e) => setGapOnly(e.target.checked)} />
              갭만 보기
            </label>
          </div>
          {controls.loading && <Loading />}
          {controls.data && controls.data.total > controls.data.items.length && (
            <p role="status">
              {controls.data.total}건 중 {controls.data.items.length}건 표시
            </p>
          )}
          {controls.data && (
            <div className="table-wrap">
              <table>
                <caption className="sr-only">요구사항 {controls.data.total}건</caption>
                <thead>
                  <tr>
                    <th scope="col">코드</th>
                    <th scope="col">제목</th>
                    <th scope="col">상태</th>
                    <th scope="col">담당</th>
                    <th scope="col">기한</th>
                    <th scope="col">
                      {levelKind} 목표/달성
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {controls.data.items.map((c) => (
                    <tr key={c.target_control_id}>
                      <th scope="row">
                        <Link to={paths.control(c.control_code, targetCode)}>{c.control_code}</Link>
                      </th>
                      <td>{c.title_ko}</td>
                      <td className="nowrap">
                        {statusLabel(c.status)}
                        {c.exclusion_state === 'requested' ? ' (제외 요청 중)' : ''}
                      </td>
                      <td>
                        <MemberName id={c.owner_member_id} />
                      </td>
                      <td>{c.due_date ?? '-'}</td>
                      <td>
                        {c.level_target ?? '-'}/{c.level_achieved ?? '-'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  )
}

function CertForm({
  target,
  editable,
  onSaved,
}: {
  target: Target
  editable: boolean
  onSaved: () => void
}) {
  const [body, setBody] = useState(target.cert_body ?? '')
  const [no, setNo] = useState(target.cert_no ?? '')
  const [until, setUntil] = useState(target.valid_until ?? '')
  const [status, setStatus] = useState(target.status)
  const [saved, setSaved] = useState(false)
  const { busy, error, run } = useAction()

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSaved(false)
    const res = await run(() =>
      patchTarget(target.target_code, {
        cert_body: body.trim() || null,
        cert_no: no.trim() || null,
        valid_until: until || null,
        status,
      }),
    )
    if (res) {
      setSaved(true)
      onSaved()
    }
  }

  if (!editable) {
    return (
      <dl className="kv">
        <dt>인증기관</dt>
        <dd>{target.cert_body ?? '-'}</dd>
        <dt>인증서 번호</dt>
        <dd>{target.cert_no ?? '-'}</dd>
        <dt>유효기간</dt>
        <dd>{target.valid_until ?? '-'}</dd>
        <dt>상태</dt>
        <dd>{statusLabel(target.status)}</dd>
      </dl>
    )
  }
  return (
    <form onSubmit={submit} className="card form" aria-labelledby="cert-title">
      <h2 id="cert-title">인증 정보</h2>
      <Field label="인증기관">
        <input value={body} onChange={(e) => setBody(e.target.value)} />
      </Field>
      <Field label="인증서 번호">
        <input value={no} onChange={(e) => setNo(e.target.value)} />
      </Field>
      <Field label="유효기간(만료일)">
        <input type="date" value={until} onChange={(e) => setUntil(e.target.value)} />
      </Field>
      <Field label="상태">
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          {['preparing', 'in_audit', 'certified', 'expired'].map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </select>
      </Field>
      <ErrorAlert error={error} />
      {saved && <p role="status">저장했습니다</p>}
      <button type="submit" disabled={busy}>
        저장
      </button>
    </form>
  )
}
