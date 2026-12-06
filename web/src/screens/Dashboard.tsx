import { Link } from 'react-router'
import { getDashboard } from '../api/endpoints'
import { ErrorAlert, Loading, Pct, ProgressBar, SCHEME_LABEL, statusLabel } from '../components/common'
import { MemberName } from '../lib/members'
import { paths } from '../lib/routes'
import { useQuery } from '../lib/useQuery'

export default function Dashboard() {
  const { data, error, loading } = useQuery('dashboard', getDashboard)

  return (
    <section aria-labelledby="dash-title">
      <h1 id="dash-title">대시보드</h1>
      <ErrorAlert error={error} />
      {loading && <Loading />}
      {data && (
        <>
          <p className="muted">
            기준일 {data.today} · 기한 임박 {data.deadline_window_days}일 이내 · 증적 승인 대기{' '}
            {data.pending_approval_count}건 · 제외 승인 대기 {data.pending_exclusion_count}건
          </p>
          <h2>인증 목표별 진척</h2>
          {data.targets.length === 0 ? (
            <p>등록된 인증 목표가 없습니다.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <caption className="sr-only">인증 목표별 진척·갭</caption>
                <thead>
                  <tr>
                    <th scope="col">목표</th>
                    <th scope="col">표준·방식</th>
                    <th scope="col">상태</th>
                    <th scope="col">진척</th>
                    <th scope="col">갭(Gap)</th>
                    <th scope="col">기한 임박</th>
                  </tr>
                </thead>
                <tbody>
                  {data.targets.map((t) => (
                    <tr key={t.target_id}>
                      <th scope="row">
                        <Link to={paths.target(t.target_code)}>{t.target_code}</Link>
                        <div className="muted small">{t.name}</div>
                      </th>
                      <td className="nowrap">
                        IEC 62443-{t.standard}
                        <div className="muted small">{SCHEME_LABEL[t.scheme] ?? t.scheme}</div>
                      </td>
                      <td className="nowrap">{statusLabel(t.status)}</td>
                      <td>
                        <Pct value={t.progress_pct} />
                        <ProgressBar value={t.progress_pct} label={`${t.target_code} 진척`} />
                        <span className="muted small">
                          {t.done}/{t.total}
                        </span>
                      </td>
                      <td>{t.gap_count}</td>
                      <td>{t.due_soon_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <h2>기한 임박</h2>
          {data.due_soon.length === 0 ? (
            <p>기한이 임박한 항목이 없습니다.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">기한</th>
                    <th scope="col">구분</th>
                    <th scope="col">항목</th>
                    <th scope="col">목표</th>
                    <th scope="col">담당</th>
                  </tr>
                </thead>
                <tbody>
                  {data.due_soon.map((d) => (
                    <tr key={`${d.kind}-${d.id}`}>
                      <td>{d.due_date}</td>
                      <td>{d.kind === 'task' ? '작업' : '요구사항'}</td>
                      <td>
                        {d.control_code ? (
                          <Link to={paths.control(d.control_code, d.target_code)}>
                            {d.control_code}
                          </Link>
                        ) : null}{' '}
                        {d.title}
                      </td>
                      <td>
                        <Link to={paths.target(d.target_code)}>{d.target_code}</Link>
                      </td>
                      <td>
                        <MemberName id={d.owner_member_id} />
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
