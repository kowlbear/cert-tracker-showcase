import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import {
  addEvidenceVersion,
  downloadVersionFile,
  getEvidence,
  getEvidenceLinks,
  linkEvidence,
  listApprovals,
  listTargetControls,
  listTargets,
  reviewVersion,
  unlinkEvidence,
} from '../api/endpoints'
import type { EvidenceDetail as EvidenceDetailData, EvidenceLinkRow, ReviewAction } from '../api/types'
import { ErrorAlert, Field, Loading, statusLabel, useAction } from '../components/common'
import {
  DECISION_LABEL,
  EvidenceStatusBadge,
  MAX_UPLOAD_MB,
  MessageAlert,
  evidenceTypeLabel,
  extensionFor,
  reviewErrorMessage,
  shortTime,
  uploadErrorMessage,
} from '../components/evidence'
import { MemberName } from '../lib/members'
import { saveBlob } from '../lib/csv'
import { paths } from '../lib/routes'
import { useSession } from '../lib/session'
import { useQuery } from '../lib/useQuery'

/** 증적 상세: 메타데이터, 버전 이력, 검토, 연결 요구사항, 검토 의견. */
export default function EvidenceDetail() {
  const { evidenceCode = '' } = useParams()
  const { canOrg } = useSession()
  const detail = useQuery(`evidence-detail:${evidenceCode}`, () => getEvidence(evidenceCode))
  const links = useQuery(`evidence-links:${evidenceCode}`, () => getEvidenceLinks(evidenceCode))
  const history = useQuery(`evidence-history:${evidenceCode}`, () =>
    listApprovals({ evidence: evidenceCode, limit: 200 }),
  )
  const e = detail.data
  const editor = canOrg('editor')

  function reloadAll() {
    detail.reload()
    links.reload()
    history.reload()
  }

  return (
    <section aria-labelledby="evd-title">
      <p>
        <Link to={paths.evidenceList}>← 증적 목록</Link>
      </p>
      <h1 id="evd-title">증적 {evidenceCode}</h1>
      <ErrorAlert error={detail.error} />
      {detail.loading && <Loading />}
      {e && (
        <>
          <p>
            <strong>{e.title}</strong> <EvidenceStatusBadge status={e.approval_status} />
          </p>
          <dl className="kv">
            <dt>유형</dt>
            <dd>{evidenceTypeLabel(e.type)}</dd>
            <dt>설명</dt>
            <dd>{e.description ?? '-'}</dd>
            <dt>현재 버전</dt>
            <dd>v{e.current_version}</dd>
            <dt>작성자</dt>
            <dd>
              <MemberName id={e.created_by} />
            </dd>
            <dt>승인 시각(UTC)</dt>
            <dd>{shortTime(e.approved_at)}</dd>
            <dt>만료일</dt>
            <dd>{e.expiry_date ?? '-'}</dd>
          </dl>

          <VersionsPanel evidence={e} onChanged={reloadAll} editable={editor} />
          <ReviewPanel evidence={e} editable={editor} onChanged={reloadAll} />
        </>
      )}

      <h2>연결된 요구사항</h2>
      <ErrorAlert error={links.error} />
      {links.loading && <Loading />}
      {links.data && (
        <LinksPanel
          evidenceCode={evidenceCode}
          rows={links.data.links}
          editable={editor}
          onChanged={() => {
            links.reload()
            detail.reload()
          }}
        />
      )}

      <h2>검토 이력과 의견(시각은 UTC)</h2>
      <ErrorAlert error={history.error} />
      {history.data && history.data.items.length === 0 && <p>검토 이력이 없습니다.</p>}
      {history.data && history.data.items.length > 0 && (
        <ul>
          {history.data.items.map((h) => (
            <li key={`${h.version_id}-${h.stage}-${h.decision}-${h.at}`}>
              {shortTime(h.at)} · v{h.version} · {DECISION_LABEL[h.decision] ?? h.decision} ·{' '}
              <MemberName id={h.actor_member_id} />
              {h.comment ? ` · 의견: ${h.comment}` : ''}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function VersionsPanel({
  evidence,
  editable,
  onChanged,
}: {
  evidence: EvidenceDetailData
  editable: boolean
  onChanged: () => void
}) {
  const [file, setFile] = useState<File | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [fileKey, setFileKey] = useState(0)
  const dl = useAction()
  const { busy, run } = useAction()

  async function download(versionId: string, version: number) {
    const res = await dl.run(() => downloadVersionFile(versionId))
    // 파일 이름은 증적 코드·버전 숫자·고정 대응표의 확장자만 쓴다(서버·사용자 문자열 없음)
    if (res) saveBlob(res.blob, `${evidence.evidence_code}_v${version}${extensionFor(res.blob.type)}`)
  }

  async function addVersion(ev: FormEvent) {
    ev.preventDefault()
    if (!file) {
      setMessage('올릴 파일을 선택해 주세요.')
      return
    }
    setMessage(null)
    const res = await run(async () => {
      try {
        return await addEvidenceVersion(evidence.evidence_code, file)
      } catch (err) {
        setMessage(uploadErrorMessage(err))
        throw err
      }
    })
    if (res) {
      setFile(null)
      setFileKey((n) => n + 1)
      onChanged()
    }
  }

  return (
    <div>
      <h2>버전 이력</h2>
      <div className="table-wrap">
        <table>
          <caption className="sr-only">버전 이력</caption>
          <thead>
            <tr>
              <th scope="col">버전</th>
              <th scope="col">SHA-256</th>
              <th scope="col">올린 사람</th>
              <th scope="col">올린 시각(UTC)</th>
              <th scope="col">승인 상태</th>
              <th scope="col">파일</th>
            </tr>
          </thead>
          <tbody>
            {evidence.versions.map((v) => (
              <tr key={v.version_id}>
                <td>v{v.version}</td>
                <td>
                  <code className="hash">{v.sha256}</code>
                </td>
                <td>
                  <MemberName id={v.uploaded_by} />
                </td>
                <td>{shortTime(v.uploaded_at)}</td>
                <td>
                  <EvidenceStatusBadge status={v.approval_status} />
                </td>
                <td>
                  <button
                    type="button"
                    disabled={dl.busy}
                    aria-label={`v${v.version} 파일 내려받기`}
                    onClick={() => void download(v.version_id, v.version)}
                  >
                    내려받기
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ErrorAlert error={dl.error} />
      {editable && (
        <form onSubmit={addVersion} className="form" aria-label="새 버전 추가">
          <h3>새 버전 추가</h3>
          <p className="muted">
            승인된 증적은 내용을 바꿀 수 없고 새 버전으로만 바뀝니다. 새 버전은 작성 중 상태로 시작해
            다시 검토를 받아야 합니다. 파일은 {MAX_UPLOAD_MB}MB 이하여야 합니다.
          </p>
          <Field label="새 버전 파일">
            <input key={fileKey} type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </Field>
          <MessageAlert message={message} />
          <button type="submit" disabled={busy}>
            새 버전 올리기
          </button>
        </form>
      )}
    </div>
  )
}

function ReviewPanel({
  evidence,
  editable,
  onChanged,
}: {
  evidence: EvidenceDetailData
  editable: boolean
  onChanged: () => void
}) {
  const [comment, setComment] = useState('')
  const [message, setMessage] = useState<string | null>(null)
  const { busy, run } = useAction()
  const current = evidence.versions.find((v) => v.version === evidence.current_version)
  if (!editable || !current) return null
  const status = current.approval_status

  async function act(action: ReviewAction) {
    if (!current) return
    if (action === 'reject' && !comment.trim()) {
      setMessage('반려 사유를 입력해 주세요.')
      return
    }
    setMessage(null)
    const res = await run(async () => {
      try {
        return await reviewVersion(current.version_id, action, comment.trim() || undefined)
      } catch (err) {
        setMessage(reviewErrorMessage(err))
        throw err
      }
    })
    if (res) {
      setComment('')
      onChanged()
    }
  }

  return (
    <section aria-labelledby="review-title">
      <h2 id="review-title">검토 (현재 버전 v{current.version})</h2>
      {(status === 'draft' || status === 'rejected') && (
        <p>
          <button type="button" disabled={busy} onClick={() => void act('submit')}>
            검토 요청(제출)
          </button>
        </p>
      )}
      {status === 'pending' && (
        <div className="form">
          <Field label="검토 의견(반려 시 필수)">
            <textarea value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} />
          </Field>
          <div className="row">
            <button type="button" disabled={busy} onClick={() => void act('approve')}>
              승인
            </button>
            <button type="button" disabled={busy} onClick={() => void act('reject')}>
              반려
            </button>
          </div>
        </div>
      )}
      {status === 'approved' && <p>현재 버전은 승인되었습니다. 바꾸려면 새 버전을 올려 주세요.</p>}
      <MessageAlert message={message} />
    </section>
  )
}

function LinksPanel({
  evidenceCode,
  rows,
  editable,
  onChanged,
}: {
  evidenceCode: string
  rows: EvidenceLinkRow[]
  editable: boolean
  onChanged: () => void
}) {
  const unlink = useAction()
  async function remove(id: string) {
    const res = await unlink.run(() => unlinkEvidence(evidenceCode, [id]))
    if (res) onChanged()
  }
  return (
    <div>
      {rows.length === 0 && <p>연결된 요구사항이 없습니다.</p>}
      {rows.length > 0 && (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">연결된 요구사항</caption>
            <thead>
              <tr>
                <th scope="col">목표</th>
                <th scope="col">요구사항</th>
                <th scope="col">상태</th>
                <th scope="col">연결한 사람</th>
                {editable && <th scope="col">해제</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.target_control_id}>
                  <td>
                    <Link to={paths.target(r.target_code)}>{r.target_code}</Link>
                  </td>
                  <td>
                    <Link to={paths.control(r.control_code, r.target_code)}>{r.control_code}</Link>{' '}
                    {r.control_title}
                  </td>
                  <td className="nowrap">{statusLabel(r.status)}</td>
                  <td>
                    <MemberName id={r.linked_by} />
                  </td>
                  {editable && (
                    <td>
                      <button
                        type="button"
                        disabled={unlink.busy}
                        aria-label={`${r.target_code} ${r.control_code} 연결 해제`}
                        onClick={() => void remove(r.target_control_id)}
                      >
                        연결 해제
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ErrorAlert error={unlink.error} />
      {editable && <LinkForm evidenceCode={evidenceCode} linked={rows} onLinked={onChanged} />}
    </div>
  )
}

function LinkForm({
  evidenceCode,
  linked,
  onLinked,
}: {
  evidenceCode: string
  linked: EvidenceLinkRow[]
  onLinked: () => void
}) {
  const targets = useQuery('targets', () => listTargets())
  const [target, setTarget] = useState('')
  const [filter, setFilter] = useState('')
  const [picked, setPicked] = useState<string[]>([])
  const controls = useQuery(target ? `link-controls:${target}` : null, () =>
    listTargetControls(target),
  )
  const { busy, error, run } = useAction()
  const already = new Set(linked.filter((l) => l.target_code === target).map((l) => l.control_code))
  const needle = filter.trim().toLowerCase()
  const items = (controls.data?.items ?? []).filter(
    (c) =>
      !already.has(c.control_code) &&
      (!needle ||
        c.control_code.toLowerCase().includes(needle) ||
        c.title_ko.toLowerCase().includes(needle)),
  )

  function toggle(code: string) {
    setPicked((p) => (p.includes(code) ? p.filter((c) => c !== code) : [...p, code]))
  }

  async function submit(ev: FormEvent) {
    ev.preventDefault()
    if (!target || picked.length === 0) return
    const res = await run(() => linkEvidence(evidenceCode, { target, control_codes: picked }))
    if (res) {
      setPicked([])
      onLinked()
    }
  }

  return (
    <form onSubmit={submit} className="form card" aria-label="요구사항 연결">
      <h3>요구사항 연결</h3>
      <Field label="목표">
        <select
          value={target}
          onChange={(e) => {
            setTarget(e.target.value)
            setPicked([])
          }}
        >
          <option value="">목표를 고르세요</option>
          {targets.data?.items.map((t) => (
            <option key={t.target_id} value={t.target_code}>
              {t.target_code} {t.name}
            </option>
          ))}
        </select>
      </Field>
      {target && (
        <>
          <Field label="요구사항 찾기">
            <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="코드·제목" />
          </Field>
          {controls.loading && <Loading />}
          <ErrorAlert error={controls.error} />
          <ul className="pick-list" aria-label="연결할 요구사항">
            {items.map((c) => (
              <li key={c.control_code}>
                <label className="radio">
                  <input
                    type="checkbox"
                    checked={picked.includes(c.control_code)}
                    onChange={() => toggle(c.control_code)}
                  />
                  <span>
                    {c.control_code} {c.title_ko}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </>
      )}
      <ErrorAlert error={error ?? targets.error} />
      <button type="submit" disabled={busy || picked.length === 0}>
        선택한 {picked.length}개 연결
      </button>
    </form>
  )
}
