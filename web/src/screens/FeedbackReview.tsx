import { useState } from 'react'
import { listFeedback } from '../api/copilot'
import { ErrorAlert, Field, Loading } from '../components/common'
import { shortTime } from '../components/evidence'
import { MemberName, MemberText } from '../lib/members'
import { useQuery } from '../lib/useQuery'

const PAGE = 50
const SOURCE_LABEL: Record<string, string> = {
  model: '모델 답변',
  model_annotated: '모델 답변(확인 필요 주석)',
  code: '코드 안내문',
}

/** 코파일럿 답변 피드백 주간 검토(회사 admin). 숫자는 서버가 준 값을 그대로 보여 준다. */
export default function FeedbackReview() {
  const [days, setDays] = useState(7)
  const [rating, setRating] = useState<'' | 'up' | 'down'>('')
  const [offset, setOffset] = useState(0)
  const list = useQuery(`feedback:${days}:${rating}:${offset}`, () =>
    listFeedback({ days, rating, limit: PAGE, offset }),
  )
  const data = list.data

  return (
    <section aria-labelledby="fb-title">
      <h1 id="fb-title">코파일럿 피드백 검토</h1>
      <div className="filters" role="group" aria-label="피드백 필터">
        <Field label="기간">
          <select
            value={days}
            onChange={(e) => {
              setOffset(0)
              setDays(Number(e.target.value))
            }}
          >
            <option value={7}>최근 7일</option>
            <option value={14}>최근 14일</option>
            <option value={30}>최근 30일</option>
            <option value={90}>최근 90일</option>
          </select>
        </Field>
        <Field label="평가">
          <select
            value={rating}
            onChange={(e) => {
              setOffset(0)
              setRating(e.target.value as '' | 'up' | 'down')
            }}
          >
            <option value="">전체</option>
            <option value="up">좋아요</option>
            <option value="down">싫어요</option>
          </select>
        </Field>
      </div>
      <ErrorAlert error={list.error} />
      {list.loading && <Loading />}
      {data && (
        <>
          <p>
            좋아요 {data.up_count}건 · 싫어요 {data.down_count}건 (조회 {data.total}건)
          </p>
          {data.items.length === 0 ? (
            <p className="muted">이 기간에 받은 피드백이 없습니다.</p>
          ) : (
            <ul className="fb-list">
              {data.items.map((it) => (
                <li key={it.feedback_id} className="card">
                  <p className="small">
                    {shortTime(it.created_at)} · {it.rating === 'up' ? '좋아요' : '싫어요'} ·{' '}
                    <MemberName id={it.member_id} /> · 시나리오 {it.scenario ?? '-'} · 출처{' '}
                    {SOURCE_LABEL[it.answer_source ?? ''] ?? it.answer_source ?? '-'}
                  </p>
                  {it.reason && (
                    <p>
                      <strong>사유</strong> <MemberText text={it.reason} />
                    </p>
                  )}
                  <p className="small">
                    <strong>질문</strong> <MemberText text={it.question ?? '-'} />
                  </p>
                  <p className="small answer">
                    <strong>답변</strong> <MemberText text={it.answer ?? '-'} />
                  </p>
                </li>
              ))}
            </ul>
          )}
          <div className="row">
            <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
              이전
            </button>
            <button
              type="button"
              disabled={offset + PAGE >= data.total}
              onClick={() => setOffset(offset + PAGE)}
            >
              다음
            </button>
          </div>
        </>
      )}
    </section>
  )
}
