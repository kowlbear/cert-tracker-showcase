import { useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import {
  createTask,
  getControl,
  getTarget,
  getTargetControl,
  listTargetControlEvidence,
  listTargetControls,
  listTasks,
  patchTargetControl,
  patchTask,
} from '../api/endpoints'
import type { TargetControl, Task } from '../api/types'
import {
  ErrorAlert,
  Field,
  Loading,
  STATUS_LABEL,
  statusLabel,
  useAction,
} from '../components/common'
import ExclusionPanel from '../components/ExclusionPanel'
import { MemberName, useMembers } from '../lib/members'
import { paths } from '../lib/routes'
import { useSession } from '../lib/session'
import { useScreenExtra } from '../lib/screenContext'
import { useQuery } from '../lib/useQuery'

/** 요구사항 상세. 목표 안(/targets/:t/controls/:c)이면 상태·담당·기한·작업·제외까지, 아니면 카탈로그 정보만. */
export default function ControlDetail() {
  const { targetCode, controlCode = '' } = useParams()
  const [search] = useSearchParams()
  // 목표 안에서는 목표의 표준(= 카탈로그 source)으로 카탈로그를 정한다. 코드가 여러 카탈로그에 있어도 409가 나지 않는다.
  const target = useQuery(targetCode ? `target:${targetCode}` : null, () => getTarget(targetCode ?? ''))
  const list = useQuery(targetCode ? `target-controls:${targetCode}` : null, () =>
    listTargetControls(targetCode ?? ''),
  )
  useScreenExtra(target.data?.product_code ? { product_code: target.data.product_code } : {})
  const catalog = targetCode ? target.data?.standard : (search.get('catalog') ?? undefined)
  const ready = !targetCode || !!target.data
  const control = useQuery(ready ? `control:${controlCode}:${catalog ?? ''}` : null, () =>
    getControl(controlCode, catalog),
  )
  const c = control.data
  // target_control_id는 목표의 요구사항 목록에서 찾는다(카탈로그 새 버전과 무관)
  const entry = targetCode ? list.data?.items.find((i) => i.control_code === controlCode) : undefined
  const missing = !!targetCode && !!list.data && !entry

  return (
    <section aria-labelledby="cd-title">
      <h1 id="cd-title">요구사항 {controlCode}</h1>
      <ErrorAlert error={target.error ?? list.error ?? control.error} />
      {(control.loading || (!!targetCode && (target.loading || list.loading))) && <Loading />}
      {missing && <p>이 목표에 포함되지 않은 요구사항입니다.</p>}
      {entry && targetCode && !c && !control.loading && (
        <p>
          <strong>{entry.title_ko}</strong>
        </p>
      )}
      {c && (
        <>
          <p>
            <strong>{c.title_ko}</strong>
          </p>
          <dl className="kv">
            <dt>카탈로그</dt>
            <dd>
              {c.catalog} {c.catalog_version}
            </dd>
            <dt>그룹</dt>
            <dd>
              {c.group_code} {c.group_name_ko}
            </dd>
            <dt>수준 유형</dt>
            <dd>{c.level_type === 'none' ? '-' : c.level_type}</dd>
            <dt>구성요소 범위</dt>
            <dd>{c.component_scope}</dd>
          </dl>
          <h2>요약(자체 작성)</h2>
          <p>{c.summary_ko ?? '요약이 없습니다.'}</p>
          <h2>증적 가이드</h2>
          <p>{c.evidence_guide_ko ?? '증적 가이드가 없습니다.'}</p>
          {c.related_controls.length > 0 && (
            <>
              <h2>관련 요구사항</h2>
              <ul>
                {c.related_controls.map((r) => (
                  <li key={`${r.direction}-${r.catalog}-${r.control_code}`}>
                    <Link to={`${paths.control(r.control_code)}?catalog=${encodeURIComponent(r.catalog)}`}>
                      {r.control_code}
                    </Link>{' '}
                    {r.title_ko}
                  </li>
                ))}
              </ul>
            </>
          )}
          {!targetCode && c.company_status.length > 0 && (
            <>
              <h2>우리 회사 목표별 상태</h2>
              <ul>
                {c.company_status.map((s) => (
                  <li key={s.target_control_id}>
                    <Link to={paths.control(c.control_code, s.target_code)}>{s.target_code}</Link>{' '}
                    {statusLabel(s.status)}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      {entry && targetCode && (
        <TargetControlWork targetCode={targetCode} targetControlId={entry.target_control_id} />
      )}
    </section>
  )
}

function TargetControlWork({
  targetCode,
  targetControlId,
}: {
  targetCode: string
  targetControlId: string
}) {
  const { canOrg } = useSession()
  const tc = useQuery(`tc:${targetControlId}`, () => getTargetControl(targetControlId))
  const tasks = useQuery(`tasks:${targetControlId}`, () =>
    listTasks({ target_control_id: targetControlId }),
  )
  const evidence = useQuery(`tc-evidence:${targetControlId}`, () =>
    listTargetControlEvidence(targetControlId),
  )
  return (
    <div>
      <h2>
        진행 관리 · <Link to={paths.target(targetCode)}>{targetCode}</Link>
      </h2>
      <ErrorAlert error={tc.error ?? tasks.error} />
      {tc.loading && <Loading />}
      {tc.data && (
        <>
          <TcForm key={`${tc.data.status}-${tc.data.owner_member_id}-${tc.data.due_date}`} tc={tc.data} editable={canOrg('editor')} onSaved={tc.reload} />
          <ExclusionPanel
            tc={tc.data}
            canRequest={canOrg('editor')}
            canDecide={canOrg('admin')}
            onChanged={tc.reload}
          />
        </>
      )}
      <h3>연결 증적</h3>
      <ErrorAlert error={evidence.error} />
      {tc.data && (
        <p role="status">
          연결 증적 {tc.data.linked_evidence_count}건 · 승인된 증적 {tc.data.approved_evidence_count}건
        </p>
      )}
      {evidence.data && evidence.data.links.length === 0 && <p>연결된 증적이 없습니다.</p>}
      {evidence.data && evidence.data.links.length > 0 && (
        <ul aria-label="연결 증적 목록">
          {evidence.data.links.map((l) => (
            <li key={l.evidence_id}>
              <Link to={paths.evidence(l.evidence_code)}>{l.evidence_code}</Link> {l.evidence_title}
            </li>
          ))}
        </ul>
      )}
      <h3>작업</h3>
      {tasks.data && tasks.data.items.length === 0 && <p>등록된 작업이 없습니다.</p>}
      {tasks.data && tasks.data.items.length > 0 && (
        <ul>
          {tasks.data.items.map((t) => (
            <TaskRow key={t.task_id} task={t} editable={canOrg('editor')} onChanged={tasks.reload} />
          ))}
        </ul>
      )}
      {canOrg('editor') && (
        <TaskForm targetCode={targetCode} targetControlId={targetControlId} onSaved={tasks.reload} />
      )}
    </div>
  )
}

function TaskRow({
  task,
  editable,
  onChanged,
}: {
  task: Task
  editable: boolean
  onChanged: () => void
}) {
  const { busy, error, run } = useAction()
  async function toggle() {
    const res = await run(() => patchTask(task.task_id, { done: !task.done_at }))
    if (res) onChanged()
  }
  return (
    <li>
      {task.title} · 기한 {task.due_date ?? '-'} · 담당 <MemberName id={task.assignee_member_id} /> ·{' '}
      {task.done_at ? '완료' : '진행 중'}
      {editable && (
        <>
          {' '}
          <button type="button" disabled={busy} onClick={() => void toggle()}>
            {task.done_at ? '다시 열기' : '완료 처리'}
          </button>
        </>
      )}
      <ErrorAlert error={error} />
    </li>
  )
}

function TcForm({
  tc,
  editable,
  onSaved,
}: {
  tc: TargetControl
  editable: boolean
  onSaved: () => void
}) {
  const { members } = useMembers()
  const [status, setStatus] = useState(tc.status)
  const [owner, setOwner] = useState(tc.owner_member_id ?? '')
  const [due, setDue] = useState(tc.due_date ?? '')
  const [note, setNote] = useState('')
  const { busy, error, run } = useAction()

  if (!editable || tc.status === 'excluded') {
    return (
      <dl className="kv">
        <dt>상태</dt>
        <dd>{statusLabel(tc.status)}</dd>
        <dt>담당</dt>
        <dd>
          <MemberName id={tc.owner_member_id} />
        </dd>
        <dt>기한</dt>
        <dd>{tc.due_date ?? '-'}</dd>
      </dl>
    )
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    const body: { status?: string; owner_member_id?: string | null; due_date?: string | null } = {}
    if (status !== tc.status) body.status = status
    if (owner !== (tc.owner_member_id ?? '')) body.owner_member_id = owner || null
    if (due !== (tc.due_date ?? '')) body.due_date = due || null
    if (Object.keys(body).length === 0) {
      setNote('변경한 내용이 없습니다')
      return
    }
    setNote('')
    const res = await run(() => patchTargetControl(tc.target_control_id, body))
    if (res) onSaved()
  }

  return (
    <form onSubmit={submit} className="form" aria-label="요구사항 진행 정보">
      <Field label="상태">
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          {['not_started', 'in_progress', 'done'].map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </select>
      </Field>
      <Field label="담당">
        <select value={owner} onChange={(e) => setOwner(e.target.value)}>
          <option value="">미지정</option>
          {members
            .filter((m) => m.status === 'active')
            .map((m) => (
              <option key={m.member_id} value={m.member_id}>
                {m.display_name}
              </option>
            ))}
        </select>
      </Field>
      <Field label="기한">
        <input type="date" value={due} onChange={(e) => setDue(e.target.value)} />
      </Field>
      <ErrorAlert error={error} />
      {note && <p role="status">{note}</p>}
      <button type="submit" disabled={busy}>
        저장
      </button>
    </form>
  )
}

function TaskForm({
  targetCode,
  targetControlId,
  onSaved,
}: {
  targetCode: string
  targetControlId: string
  onSaved: () => void
}) {
  const [title, setTitle] = useState('')
  const [due, setDue] = useState('')
  const { busy, error, run } = useAction()

  async function submit(e: FormEvent) {
    e.preventDefault()
    const res = await run(() =>
      createTask({
        target: targetCode,
        target_control_id: targetControlId,
        title: title.trim(),
        due_date: due || null,
      }),
    )
    if (res) {
      setTitle('')
      setDue('')
      onSaved()
    }
  }

  return (
    <form onSubmit={submit} className="form" aria-label="작업 추가">
      <Field label="작업 제목">
        <input value={title} onChange={(e) => setTitle(e.target.value)} required />
      </Field>
      <Field label="기한">
        <input type="date" value={due} onChange={(e) => setDue(e.target.value)} />
      </Field>
      <ErrorAlert error={error} />
      <button type="submit" disabled={busy}>
        작업 추가
      </button>
    </form>
  )
}
