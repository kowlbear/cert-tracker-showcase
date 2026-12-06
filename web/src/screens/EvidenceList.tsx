import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { createEvidence, listEvidence } from '../api/endpoints'
import { ErrorAlert, Field, Loading, useAction } from '../components/common'
import {
  EVIDENCE_STATUS_LABEL,
  EVIDENCE_TYPE_LABEL,
  EvidenceStatusBadge,
  MAX_UPLOAD_MB,
  MessageAlert,
  evidenceTypeLabel,
  uploadErrorMessage,
} from '../components/evidence'
import { paths } from '../lib/routes'
import { useSession } from '../lib/session'
import { useQuery } from '../lib/useQuery'

/** 증적 목록·검색·업로드. */
export default function EvidenceList() {
  const { canOrg } = useSession()
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [applied, setApplied] = useState({ q: '', status: '' })
  const list = useQuery(`evidence:${applied.q}:${applied.status}`, () =>
    listEvidence({ q: applied.q, status: applied.status, limit: 200 }),
  )

  function search(e: FormEvent) {
    e.preventDefault()
    setApplied({ q: q.trim(), status })
  }

  return (
    <section aria-labelledby="ev-title">
      <h1 id="ev-title">증적</h1>
      <form onSubmit={search} className="filters" aria-label="증적 검색">
        <Field label="검색어">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="제목·유형·설명·코드" />
        </Field>
        <Field label="승인 상태">
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">전체</option>
            {Object.entries(EVIDENCE_STATUS_LABEL).map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <button type="submit">검색</button>
      </form>
      <ErrorAlert error={list.error} />
      {list.loading && <Loading />}
      {list.data && list.data.items.length === 0 && <p>조건에 맞는 증적이 없습니다.</p>}
      {list.data && list.data.items.length > 0 && (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">증적 목록</caption>
            <thead>
              <tr>
                <th scope="col">코드</th>
                <th scope="col">제목</th>
                <th scope="col">유형</th>
                <th scope="col">현재 버전</th>
                <th scope="col">승인 상태</th>
                <th scope="col">연결 요구사항</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((e) => (
                <tr key={e.evidence_id}>
                  <td>
                    <Link to={paths.evidence(e.evidence_code)}>{e.evidence_code}</Link>
                  </td>
                  <td>{e.title}</td>
                  <td>{evidenceTypeLabel(e.type)}</td>
                  <td>v{e.current_version}</td>
                  <td>
                    <EvidenceStatusBadge status={e.approval_status} />
                  </td>
                  <td>{e.link_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {canOrg('editor') ? (
        <UploadForm onCreated={list.reload} />
      ) : (
        <p className="muted">증적 업로드는 편집자 이상만 할 수 있습니다.</p>
      )}
    </section>
  )
}

function UploadForm({ onCreated }: { onCreated: () => void }) {
  const navigate = useNavigate()
  const [title, setTitle] = useState('')
  const [type, setType] = useState('procedure')
  const [description, setDescription] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const { busy, run } = useAction()

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!file) {
      setMessage('업로드할 파일을 선택해 주세요.')
      return
    }
    setMessage(null)
    try {
      const created = await run(async () => {
        try {
          return await createEvidence({
            title: title.trim(),
            type,
            description: description.trim(),
            file,
          })
        } catch (err) {
          setMessage(uploadErrorMessage(err))
          throw err
        }
      })
      if (created) {
        onCreated()
        void navigate(paths.evidence(created.evidence_code))
      }
    } catch {
      /* 메시지는 위에서 표시했다 */
    }
  }

  return (
    <form onSubmit={submit} className="form card" aria-label="증적 업로드">
      <h2>증적 업로드</h2>
      <p className="muted">파일은 {MAX_UPLOAD_MB}MB 이하, 빈 파일은 올릴 수 없습니다. 올린 증적은 작성 중 상태로 시작합니다.</p>
      <Field label="제목">
        <input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} />
      </Field>
      <Field label="유형">
        <select value={type} onChange={(e) => setType(e.target.value)}>
          {Object.entries(EVIDENCE_TYPE_LABEL).map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="설명">
        <textarea value={description} onChange={(e) => setDescription(e.target.value)} maxLength={4000} />
      </Field>
      <Field label="파일">
        <input type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </Field>
      <MessageAlert message={message} />
      <button type="submit" disabled={busy}>
        업로드
      </button>
    </form>
  )
}
