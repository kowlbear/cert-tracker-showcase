import { useState } from 'react'
import { decideExclusion } from '../api/endpoints'
import type { TargetControl } from '../api/types'
import { ErrorAlert, EXCLUSION_BASIS_LABEL, useAction } from './common'

interface Props {
  tc: TargetControl
  canRequest: boolean // editor 이상
  canDecide: boolean // admin
  onChanged: () => void
}

/** 제외 요청·승인·반려. 사유는 필수이며 비어 있으면 요청을 보내지 않는다(서버도 422로 거부한다). */
export default function ExclusionPanel({ tc, canRequest, canDecide, onChanged }: Props) {
  const [reason, setReason] = useState('')
  const [basis, setBasis] = useState<'not_applicable' | 'scope'>('not_applicable')
  const { busy, error, setError, run } = useAction()

  async function send(action: 'request' | 'approve' | 'reject') {
    if (!reason.trim()) {
      setError(new Error('제외 사유를 입력하세요'))
      return
    }
    const res = await run(() =>
      decideExclusion(tc.target_control_id, action, reason.trim(), action === 'request' ? basis : undefined),
    )
    if (res) {
      setReason('')
      onChanged()
    }
  }

  if (tc.exclusion_state === 'excluded') {
    return (
      <section aria-labelledby="ex-title">
        <h3 id="ex-title">제외</h3>
        <p>
          이 요구사항은 제외되었습니다. 사유: {tc.exclusion_reason}
          {tc.exclusion_basis && <> · 근거: {EXCLUSION_BASIS_LABEL[tc.exclusion_basis]}</>}
        </p>
      </section>
    )
  }

  const pending = tc.exclusion_state === 'requested'
  const showRequest = !pending && canRequest
  const showDecide = pending && canDecide
  return (
    <section aria-labelledby="ex-title">
      <h3 id="ex-title">제외</h3>
      {pending && (
        <p>
          제외 요청 중입니다. 요청 사유: {tc.exclusion_reason}
          {tc.exclusion_basis && <> · 근거: {EXCLUSION_BASIS_LABEL[tc.exclusion_basis]}</>}
        </p>
      )}
      {(showRequest || showDecide) && (
        <div className="form">
          {showRequest && (
            <label className="field">
              <span>제외 근거</span>
              <select value={basis} onChange={(e) => setBasis(e.target.value as 'not_applicable' | 'scope')}>
                <option value="not_applicable">{EXCLUSION_BASIS_LABEL.not_applicable}</option>
                {/* 스킴별 허용 여부는 서버 규칙(scheme_rules.py)이 정하고, 막히면 422 문구로 알린다 (ADR-016 결정 7) */}
                <option value="scope">{EXCLUSION_BASIS_LABEL.scope}</option>
              </select>
            </label>
          )}
          <label className="field">
            <span>제외 사유(필수)</span>
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={2} />
          </label>
          <ErrorAlert error={error} />
          <div className="row">
            {showRequest && (
              <button type="button" disabled={busy} onClick={() => void send('request')}>
                제외 요청
              </button>
            )}
            {showDecide && (
              <>
                <button type="button" disabled={busy} onClick={() => void send('approve')}>
                  제외 승인
                </button>
                <button type="button" disabled={busy} onClick={() => void send('reject')}>
                  제외 반려
                </button>
              </>
            )}
          </div>
        </div>
      )}
      {!showRequest && !showDecide && !pending && <p className="muted">제외 요청 권한이 없습니다.</p>}
    </section>
  )
}
