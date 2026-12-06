import { useState } from 'react'
import { Link } from 'react-router'
import { exportApprovalsCsv, listApprovals } from '../api/endpoints'
import { ErrorAlert, Field, Loading } from '../components/common'
import CsvExport from '../components/CsvExport'
import { DECISION_LABEL, shortTime } from '../components/evidence'
import { MemberName } from '../lib/members'
import { paths } from '../lib/routes'
import { useQuery } from '../lib/useQuery'

/** 승인 이력(viewer 이상): 누가·언제·어떤 버전을 제출·승인·반려했는지. */
export default function Approvals() {
  const [decision, setDecision] = useState('')
  const list = useQuery(`approvals:${decision}`, () => listApprovals({ decision, limit: 1000 }))
  return (
    <section aria-labelledby="ap-title">
      <h1 id="ap-title">승인 이력</h1>
      <div className="filters">
        <Field label="결정">
          <select value={decision} onChange={(e) => setDecision(e.target.value)}>
            <option value="">전체</option>
            {Object.entries(DECISION_LABEL).map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <CsvExport fetchCsv={() => exportApprovalsCsv({ decision })} filename="approval-history" />
      <ErrorAlert error={list.error} />
      {list.loading && <Loading />}
      {list.data && list.data.items.length === 0 && <p>승인 이력이 없습니다.</p>}
      {list.data && list.data.items.length > 0 && (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">승인 이력(시각은 UTC)</caption>
            <thead>
              <tr>
                <th scope="col">시각(UTC)</th>
                <th scope="col">증적</th>
                <th scope="col">버전</th>
                <th scope="col">결정</th>
                <th scope="col">처리한 사람</th>
                <th scope="col">올린 사람</th>
                <th scope="col">의견</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((h) => (
                <tr key={`${h.version_id}-${h.stage}-${h.decision}-${h.at}`}>
                  <td>{shortTime(h.at)}</td>
                  <td>
                    <Link to={paths.evidence(h.evidence_code)}>{h.evidence_code}</Link>
                  </td>
                  <td>v{h.version}</td>
                  <td>{DECISION_LABEL[h.decision] ?? h.decision}</td>
                  <td>
                    <MemberName id={h.actor_member_id} />
                  </td>
                  <td>
                    <MemberName id={h.uploaded_by} />
                  </td>
                  <td>{h.comment ?? '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
