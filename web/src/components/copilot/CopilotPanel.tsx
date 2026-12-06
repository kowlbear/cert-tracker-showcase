import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link } from 'react-router'
import { ApiRequestError } from '../../api/client'
import {
  createCopilotSession,
  listSessionProposals,
  streamCopilotMessage,
  type CopilotEvent,
  type ProposalEvent,
} from '../../api/copilot'
import {
  agentLabel,
  citationChipText,
  citationPath,
  describeView,
  toolLabel,
  errorMessage,
  quickQuestions,
} from '../../lib/copilotNav'
import { applyEvent, newTurn, runningStep, type Turn } from '../../lib/copilotTurn'
import { useScreenView } from '../../lib/screenContext'
import { useSession } from '../../lib/session'
import { AnswerMarkdown } from './AnswerMarkdown'
import { FeedbackBar } from './FeedbackBar'
import { ProposalCard } from './ProposalCard'

export const AI_NOTICE = 'AI 답변은 법률 자문이 아니며 인증 결과는 인증기관이 판단합니다'
const QUESTION_MAX = 1000

function Elapsed() {
  const [sec, setSec] = useState(0)
  useEffect(() => {
    const id = setInterval(() => setSec((n) => n + 1), 1000)
    return () => clearInterval(id)
  }, [])
  return <span className="small muted"> · {sec}초 경과</span>
}

function AssistantTurn({
  turn,
  isAdmin,
  canDecide,
  busy,
  onRetry,
}: {
  turn: Turn
  isAdmin: boolean
  canDecide: boolean
  /** 다른 답변이 스트리밍 중이면 [다시 시도]를 끈다 */
  busy: boolean
  onRetry: (question: string) => void
}) {
  const streaming = turn.status === 'streaming'
  const running = runningStep(turn)
  const failed = turn.done?.coverage?.failed ?? []
  const retryable =
    turn.status === 'disconnected' || (turn.status === 'error' && turn.error?.retryable)
  return (
    <div className="msg msg--assistant">
      {streaming && (
        <div role="status" className="steps">
          {turn.retrying ? (
            <p>답변을 다시 확인하는 중입니다…</p>
          ) : (
            <p>
              {running ? `${agentLabel(running)} 중…` : '요청을 보내는 중…'}
              <Elapsed />
            </p>
          )}
          {turn.steps.some((s) => s.state === 'done') && (
            <ul className="steps__done">
              {turn.steps
                .filter((s) => s.state === 'done')
                .map((s, i) => (
                  <li key={`${s.name}-${i}`}>{agentLabel(s.name)} 완료</li>
                ))}
            </ul>
          )}
        </div>
      )}
      {turn.text && <AnswerMarkdown text={turn.text} streaming={streaming} />}
      {turn.done?.annotated && (
        <p className="small">
          <span className="badge badge--warn">(확인 필요)</span> 근거를 확인하지 못한 부분이 있어 표시를
          붙인 답변입니다.
        </p>
      )}
      {failed.length > 0 && (
        <div className="coverage" role="note">
          <strong>일부 정보를 불러오지 못했습니다</strong>
          <ul>
            {failed.map((name) => (
              <li key={name}>{toolLabel(name)}</li>
            ))}
          </ul>
        </div>
      )}
      {turn.citations.length > 0 && (
        <ul className="chips" aria-label="근거">
          {turn.citations.map((c, i) => {
            const to = citationPath(c, turn.view, isAdmin)
            const text = citationChipText(c)
            return (
              <li key={`${c.type}-${c.id}-${i}`}>
                {to ? (
                  <Link className="chip" to={to} title={c.title || undefined}>
                    {text}
                  </Link>
                ) : (
                  <span className="chip chip--plain" title={c.title || undefined}>
                    {text}
                  </span>
                )}
                {c.title && <span className="small muted"> {c.title}</span>}
              </li>
            )
          })}
        </ul>
      )}
      {turn.proposals.map((p) => (
        <ProposalCard key={p.proposal_id} proposal={p} canDecide={canDecide} />
      ))}
      {turn.status === 'aborted' && <p className="small muted">답변을 중지했습니다.</p>}
      {(turn.status === 'error' || turn.status === 'disconnected') && (
        <div role="alert" className="alert">
          <p>
            {turn.status === 'disconnected'
              ? errorMessage('stream_closed', '')
              : errorMessage(turn.error?.code ?? '', turn.error?.message ?? '오류가 발생했습니다.')}
          </p>
          {retryable && (
            <button type="button" disabled={busy} onClick={() => onRetry(turn.question)}>
              다시 시도
            </button>
          )}
        </div>
      )}
      {turn.status === 'done' && turn.done?.message_id && (
        <FeedbackBar messageId={turn.done.message_id} />
      )}
    </div>
  )
}

/** 인증 코파일럿 패널. 대화는 메모리에만 둔다. */
export function CopilotPanel({ open }: { open: boolean }) {
  const { session, canOrg } = useSession()
  const view = useScreenView()
  const token = session?.kind === 'member' ? session.token : null

  const [turns, setTurns] = useState<Turn[]>([])
  const [restored, setRestored] = useState<ProposalEvent[]>([])
  const [input, setInput] = useState('')
  const sessionIdRef = useRef<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const seqRef = useRef(0)
  const genRef = useRef(0) // 로그아웃·계정 전환마다 올라간다
  const viewRef = useRef(view)
  const listRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    viewRef.current = view
  })

  const streaming = turns.some((t) => t.status === 'streaming')

  const stop = useCallback(() => {
    abortRef.current?.abort()
    // 스트림이 실제로 닫히기를 기다리지 않고 바로 중지 상태로 바꾼다(다음 질문을 막지 않는다)
    setTurns((all) => all.map((t) => (t.status === 'streaming' ? { ...t, status: 'aborted' } : t)))
  }, [])

  // 로그아웃·계정 전환: 진행 중인 스트림을 끊고 대화와 세션을 버린다
  useEffect(() => {
    return () => {
      genRef.current += 1
      abortRef.current?.abort()
      abortRef.current = null
      sessionIdRef.current = null
      setTurns([])
      setRestored([])
      setInput('')
    }
  }, [token])

  // 패널을 닫으면 진행 중인 스트림을 끊는다. 다시 열면 세션의 대기 중 제안을 복원한다.
  useEffect(() => {
    if (!open) {
      abortRef.current?.abort()
      return
    }
    const sid = sessionIdRef.current
    if (!sid || !canOrg('editor')) return
    let cancelled = false
    listSessionProposals(sid)
      .then((res) => {
        if (cancelled) return
        setRestored(
          res.items.map((p) => ({
            proposal_id: p.proposal_id,
            kind: p.kind,
            summary: p.summary,
            status: p.status,
            expires_at: p.expires_at,
          })),
        )
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  useEffect(() => () => abortRef.current?.abort(), [])

  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [turns])

  const send = useCallback(
    async (question: string) => {
      const q = question.trim()
      if (!q || !token) return
      abortRef.current?.abort()
      const controller = new AbortController()
      abortRef.current = controller
      const id = `t${++seqRef.current}`
      const sendView = viewRef.current
      const gen = genRef.current
      const update = (fn: (t: Turn) => Turn) =>
        setTurns((all) => all.map((t) => (t.id === id ? fn(t) : t)))
      setTurns((all) => [...all, newTurn(id, q, sendView)])
      let terminal = false
      try {
        if (!sessionIdRef.current) {
          const created = await createCopilotSession(sendView)
          // 만들어진 세션은 [중지]를 눌렀어도 보관한다(다음 질문에 쓴다). 계정이 바뀐 뒤면 버린다.
          if (genRef.current !== gen) throw new DOMException('aborted', 'AbortError')
          sessionIdRef.current = created.session_id
          if (controller.signal.aborted) throw new DOMException('aborted', 'AbortError')
        }
        await streamCopilotMessage(
          sessionIdRef.current,
          { question: q, view: sendView },
          (ev: CopilotEvent) => {
            // 중지·끊김 뒤에 늦게 온 이벤트는 반영하지 않는다
            if (controller.signal.aborted) return
            if (ev.type === 'done' || ev.type === 'error') terminal = true
            update((t) => applyEvent(t, ev))
          },
          controller.signal,
        )
        if (!terminal) update((t) => ({ ...t, status: 'disconnected' }))
      } catch (e) {
        if (controller.signal.aborted) {
          update((t) => (t.status === 'streaming' ? { ...t, status: 'aborted' } : t))
        } else if (e instanceof ApiRequestError) {
          if (e.status === 404) sessionIdRef.current = null // 세션이 사라졌으면 다음에 새로 만든다
          update((t) => ({
            ...t,
            status: 'error',
            error: {
              code: e.code,
              message: e.status === 404 ? '코파일럿 세션을 찾을 수 없습니다.' : e.message,
              retryable: e.status === 0 || e.status === 404 || e.status >= 500,
            },
          }))
        } else if (!terminal) {
          update((t) => ({ ...t, status: 'disconnected' }))
        }
      } finally {
        if (abortRef.current === controller) abortRef.current = null
      }
    },
    [token],
  )

  function submit(e?: FormEvent) {
    e?.preventDefault()
    if (streaming || !input.trim()) return
    const q = input
    setInput('')
    void send(q)
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    // 한글 조합 중 Enter는 전송이 아니다
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  if (!token) {
    return (
      <div className="copilot__inner">
        <h2>인증 코파일럿</h2>
        <p className="muted">
          {session ? '코파일럿은 회사 계정으로 로그인했을 때 쓸 수 있습니다.' : '로그인하면 코파일럿을 쓸 수 있습니다.'}
        </p>
        <p className="small muted">{AI_NOTICE}</p>
      </div>
    )
  }

  const canDecide = canOrg('editor')
  const isAdmin = canOrg('admin')
  const quick = quickQuestions(view)
  const shownIds = new Set(turns.flatMap((t) => t.proposals.map((p) => p.proposal_id)))
  const pendingRestored = restored.filter((p) => !shownIds.has(p.proposal_id))

  return (
    <div className="copilot__inner">
      <h2>인증 코파일럿</h2>
      <div className="quick" role="group" aria-label="빠른 질문">
        {quick.map((q) => (
          <button
            key={q.key}
            type="button"
            disabled={q.disabled || streaming}
            title={q.hint}
            onClick={() => void send(q.question)}
          >
            {q.label}
          </button>
        ))}
      </div>
      <div
        ref={listRef}
        className="messages"
        aria-label="대화"
        aria-live="polite"
        aria-busy={streaming}
      >
        {turns.length === 0 && <p className="muted small">질문하면 회사 데이터를 근거로 답합니다.</p>}
        {turns.map((t) => (
          <div key={t.id} className="turn">
            <div className="msg msg--user">
              <p>{t.question}</p>
            </div>
            <AssistantTurn
              turn={t}
              isAdmin={isAdmin}
              canDecide={canDecide}
              busy={streaming}
              onRetry={(q) => void send(q)}
            />
          </div>
        ))}
        {pendingRestored.length > 0 && (
          <div className="turn">
            <p className="small muted">확인을 기다리는 제안</p>
            {pendingRestored.map((p) => (
              <ProposalCard key={p.proposal_id} proposal={p} canDecide={canDecide} />
            ))}
          </div>
        )}
      </div>
      <form onSubmit={submit} className="composer">
        <label>
          <span className="sr-only">코파일럿에 질문</span>
          <textarea
            value={input}
            rows={2}
            maxLength={QUESTION_MAX}
            placeholder="질문을 입력하세요(Enter 전송, Shift+Enter 줄바꿈)"
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
          />
        </label>
        <p className="small muted" data-testid="copilot-context">
          첨부되는 화면 문맥: {describeView(view)}
        </p>
        <div className="row">
          <button type="submit" disabled={streaming || !input.trim()}>
            보내기
          </button>
          {streaming && (
            <button type="button" onClick={stop}>
              중지
            </button>
          )}
        </div>
      </form>
      <p className="small muted copilot__notice">{AI_NOTICE}</p>
    </div>
  )
}
