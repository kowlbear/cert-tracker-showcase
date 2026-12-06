import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { ApiRequestError } from '../../api/client'
import {
  decideProposal,
  getProposal,
  type ProposalEvent,
  type ProposalSummary,
  type ProposalView,
} from '../../api/copilot'
import { decisionErrorMessage, proposalResultPath } from '../../lib/copilotNav'

const KIND_LABEL = { task: '작업 만들기 제안', evidence_link: '증적 연결 제안' } as const

function formatExpiry(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString('ko-KR')
}

/** 코파일럿 제안 확인 카드. 확인(accept) 전에는 아무것도 반영되지 않는다. */
export function ProposalCard({
  proposal,
  canDecide,
}: {
  proposal: ProposalEvent
  canDecide: boolean
}) {
  const [detail, setDetail] = useState<ProposalSummary>(proposal.summary ?? {})
  const [result, setResult] = useState<ProposalView | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [settled, setSettled] = useState<'expired' | 'decided' | null>(null)
  const [load, setLoad] = useState<'loading' | 'ok' | 'failed'>('loading')
  const [tick, setTick] = useState(0)

  // 이벤트에는 코드만 오므로 제목·기한은 제안 조회로 채운다. 작업 제안은 내용을 본 뒤에만 확인할 수 있다.
  useEffect(() => {
    let cancelled = false
    getProposal(proposal.proposal_id)
      .then((v) => {
        if (cancelled) return
        setDetail((prev) => ({ ...prev, ...v.summary }))
        if (v.status !== 'pending') setResult(v) // 이미 처리·만료된 제안은 바로 정리된 상태로
        setLoad('ok')
      })
      .catch(() => {
        if (!cancelled) setLoad('failed')
      })
    return () => {
      cancelled = true
    }
  }, [proposal.proposal_id, tick])

  async function decide(decision: 'accept' | 'reject') {
    setBusy(true)
    setError(null)
    try {
      setResult(await decideProposal(proposal.proposal_id, decision))
    } catch (e) {
      if (e instanceof ApiRequestError) {
        setError(decisionErrorMessage(e.status, e.code))
        if (e.code === 'proposal_expired') setSettled('expired')
        else if (e.code === 'proposal_already_decided' || e.code === 'already_linked')
          setSettled('decided')
      } else {
        setError('제안을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요.')
      }
    } finally {
      setBusy(false)
    }
  }

  const expiry = formatExpiry(proposal.expires_at)
  const resultPath = result?.status === 'accepted' ? proposalResultPath(result) : null
  const needsDetail = proposal.kind === 'task'
  const confirmDisabled = !canDecide || busy || (needsDetail && load !== 'ok')

  return (
    <section className="proposal" aria-label={KIND_LABEL[proposal.kind] ?? '제안'}>
      <h4>{KIND_LABEL[proposal.kind] ?? '제안'}</h4>
      <dl className="proposal__dl">
        {detail.target_code && (
          <>
            <dt>목표</dt>
            <dd>{detail.target_code}</dd>
          </>
        )}
        {detail.control_code && (
          <>
            <dt>요구사항</dt>
            <dd>{detail.control_code}</dd>
          </>
        )}
        {detail.evidence_code && (
          <>
            <dt>증적</dt>
            <dd>{detail.evidence_code}</dd>
          </>
        )}
        {detail.title && (
          <>
            <dt>제목</dt>
            <dd>{detail.title}</dd>
          </>
        )}
        {detail.due_date && (
          <>
            <dt>기한</dt>
            <dd>{detail.due_date}</dd>
          </>
        )}
        {expiry && (
          <>
            <dt>만료</dt>
            <dd>{expiry}</dd>
          </>
        )}
      </dl>
      {!result && !settled && (
        <>
          <p className="small muted">확인을 누르면 반영됩니다. 확인 전에는 아무것도 바뀌지 않습니다.</p>
          <div className="row">
            <button type="button" disabled={confirmDisabled} onClick={() => decide('accept')}>
              확인
            </button>
            <button type="button" disabled={!canDecide || busy} onClick={() => decide('reject')}>
              취소
            </button>
          </div>
          {needsDetail && load === 'loading' && <p className="small muted">내용을 불러오는 중입니다…</p>}
          {needsDetail && load === 'failed' && (
            <p role="alert" className="alert">
              내용을 불러오지 못했습니다.{' '}
              <button
                type="button"
                onClick={() => {
                  setLoad('loading')
                  setTick((n) => n + 1)
                }}
              >
                다시 불러오기
              </button>
            </p>
          )}
          {!canDecide && <p className="small muted">열람 권한으로는 제안을 확인할 수 없습니다.</p>}
        </>
      )}
      {result?.status === 'accepted' && (
        <p role="status">
          반영되었습니다.{' '}
          {resultPath && <Link to={resultPath}>결과 보기</Link>}
        </p>
      )}
      {result?.status === 'expired' && <p role="status">제안이 만료되어 반영하지 않았습니다.</p>}
      {result?.status === 'rejected' && <p role="status">제안을 취소했습니다. 반영된 것은 없습니다.</p>}
      {error && (
        <p role="alert" className="alert">
          {error}
        </p>
      )}
    </section>
  )
}
