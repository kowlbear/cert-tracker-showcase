import { useState, type FormEvent } from 'react'
import { exportAuditCsv, listAudit, verifyAuditChain, type AuditFilter } from '../api/endpoints'
import type { ChainVerify } from '../api/types'
import { ErrorAlert, Field, Loading, useAction } from '../components/common'
import CsvExport from '../components/CsvExport'
import { shortTime } from '../components/evidence'
import { MemberName } from '../lib/members'
import { useQuery } from '../lib/useQuery'

const PAGE = 50

function toIso(local: string): string | undefined {
  if (!local) return undefined
  const d = new Date(local)
  return Number.isNaN(d.getTime()) ? undefined : d.toISOString()
}

/** 감사 로그(admin): 필터 조회, 페이지, 해시 체인 검증, CSV 내보내기. */
export default function AuditLog() {
  const [form, setForm] = useState({ object_type: '', object_id: '', action: '', since: '', until: '' })
  const [filter, setFilter] = useState<AuditFilter>({})
  const [offset, setOffset] = useState(0)
  const key = `audit:${JSON.stringify(filter)}:${offset}`
  const list = useQuery(key, () => listAudit(filter, PAGE, offset))
  const verify = useAction()
  const [result, setResult] = useState<ChainVerify | null>(null)

  function apply(e: FormEvent) {
    e.preventDefault()
    setOffset(0)
    setFilter({
      object_type: form.object_type.trim() || undefined,
      object_id: form.object_id.trim() || undefined,
      action: form.action.trim() || undefined,
      since: toIso(form.since),
      until: toIso(form.until),
    })
  }

  async function runVerify() {
    const res = await verify.run(verifyAuditChain)
    if (res) setResult(res)
  }

  const set = (k: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [k]: e.target.value }))

  return (
    <section aria-labelledby="au-title">
      <h1 id="au-title">감사 로그</h1>
      <div className="card">
        <h2>해시 체인 검증</h2>
        <button type="button" disabled={verify.busy} onClick={() => void runVerify()}>
          체인 검증 실행
        </button>
        <ErrorAlert error={verify.error} />
        {result && <ChainResult r={result} />}
      </div>

      <form onSubmit={apply} className="filters" aria-label="감사 로그 필터">
        <Field label="대상 유형">
          <input value={form.object_type} onChange={set('object_type')} placeholder="evidence" />
        </Field>
        <Field label="대상 ID 또는 증적 코드">
          <input value={form.object_id} onChange={set('object_id')} placeholder="EV-0001" />
        </Field>
        <Field label="행위">
          <input value={form.action} onChange={set('action')} placeholder="evidence. 또는 evidence.approved" />
        </Field>
        <Field label="시작(포함, 현지 시각)">
          <input type="datetime-local" value={form.since} onChange={set('since')} />
        </Field>
        <Field label="끝(미포함, 현지 시각)">
          <input type="datetime-local" value={form.until} onChange={set('until')} />
        </Field>
        <button type="submit">조회</button>
      </form>
      <CsvExport fetchCsv={() => exportAuditCsv(filter)} filename="audit" />

      <ErrorAlert error={list.error} />
      {list.loading && <Loading />}
      {list.data && list.data.items.length === 0 && <p>조건에 맞는 감사 이벤트가 없습니다.</p>}
      {list.data && list.data.items.length > 0 && (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">감사 이벤트(시각은 UTC)</caption>
            <thead>
              <tr>
                <th scope="col">번호</th>
                <th scope="col">시각(UTC)</th>
                <th scope="col">행위자</th>
                <th scope="col">행위</th>
                <th scope="col">대상</th>
                <th scope="col">버전</th>
                <th scope="col">내용</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((ev) => (
                <tr key={ev.id}>
                  <td>{ev.id}</td>
                  <td>{shortTime(ev.at)}</td>
                  <td>
                    <MemberName id={ev.actor_member_id} />
                  </td>
                  <td>{ev.action}</td>
                  <td>{ev.object_code ?? ev.object_type}</td>
                  <td>{ev.object_version ?? '-'}</td>
                  <td>
                    <details>
                      <summary>보기</summary>
                      <pre className="payload">{JSON.stringify(ev.payload, null, 2)}</pre>
                    </details>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="row">
        <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
          이전 페이지
        </button>
        <span className="small">
          {list.data && list.data.items.length > 0
            ? `${offset + 1}–${offset + list.data.items.length}번째`
            : '-'}
        </span>
        <button
          type="button"
          disabled={!list.data || list.data.items.length < PAGE}
          onClick={() => setOffset(offset + PAGE)}
        >
          다음 페이지
        </button>
      </div>
    </section>
  )
}

/** 서버가 준 값을 그대로 보여 준다(다시 계산하지 않는다). */
function ChainResult({ r }: { r: ChainVerify }) {
  return (
    <div role="status" aria-label="체인 검증 결과">
      <p>
        <strong className={r.valid ? 'ok' : 'bad'}>
          {r.valid ? '체인이 유효합니다(valid)' : '체인에 문제가 있습니다(invalid)'}
        </strong>
      </p>
      <dl className="kv">
        <dt>전체 이벤트 수(total)</dt>
        <dd>{r.total}</dd>
        <dt>연결된 수(linked)</dt>
        <dd>{r.linked}</dd>
        <dt>해시 불일치(bad)</dt>
        <dd>{r.bad}</dd>
        <dt>끊긴 이벤트(unlinked)</dt>
        <dd>{r.unlinked}</dd>
        <dt>시작점 수(heads)</dt>
        <dd>{r.heads}</dd>
        <dt>분기 수(forks)</dt>
        <dd>{r.forks}</dd>
        {r.first_bad_id !== null && (
          <>
            <dt>첫 불일치 번호</dt>
            <dd>{r.first_bad_id}</dd>
          </>
        )}
        <dt>검증 시각({r.timezone})</dt>
        <dd>{shortTime(r.verified_at)}</dd>
      </dl>
    </div>
  )
}
