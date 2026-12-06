import { useState } from 'react'
import { describeError } from '../../api/client'
import { FEEDBACK_REASON_MAX, sendFeedback } from '../../api/copilot'

/** 답변 평가. 같은 답변에 다시 보내면 서버가 갱신한다. */
export function FeedbackBar({ messageId }: { messageId: string }) {
  const [sent, setSent] = useState<'up' | 'down' | null>(null)
  const [askReason, setAskReason] = useState(false)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(rating: 'up' | 'down', why?: string) {
    setBusy(true)
    setError(null)
    try {
      const res = await sendFeedback(messageId, rating, why?.trim() || undefined)
      setSent(res.rating)
      setAskReason(false)
    } catch (e) {
      setError(describeError(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="feedback">
      <div className="row">
        <button
          type="button"
          aria-pressed={sent === 'up'}
          disabled={busy}
          onClick={() => submit('up')}
        >
          좋아요
        </button>
        <button
          type="button"
          aria-pressed={sent === 'down'}
          disabled={busy}
          onClick={() => setAskReason(true)}
        >
          싫어요
        </button>
        {sent && <span role="status" className="small muted">평가를 보냈습니다({sent === 'up' ? '좋아요' : '싫어요'})</span>}
      </div>
      {askReason && (
        <div className="feedback__reason">
          <label>
            <span className="small">사유(선택)</span>
            <textarea
              value={reason}
              maxLength={FEEDBACK_REASON_MAX}
              rows={2}
              onChange={(e) => setReason(e.target.value)}
            />
          </label>
          <span className="small muted">
            {reason.length}/{FEEDBACK_REASON_MAX}
          </span>
          <div className="row">
            <button type="button" disabled={busy} onClick={() => submit('down', reason)}>
              싫어요 보내기
            </button>
            <button type="button" onClick={() => setAskReason(false)}>
              닫기
            </button>
          </div>
        </div>
      )}
      {error && (
        <p role="alert" className="alert">
          {error}
        </p>
      )}
    </div>
  )
}
