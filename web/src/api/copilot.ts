// 코파일럿 API. 형태의 기준은 서버 코드(api/app/copilot/events.py, schemas/copilot.py, services/proposal_service.py).
import { apiFetch, apiFetchStream, ApiRequestError } from './client'
import { readSseStream } from '../lib/sse'
import type { ScreenView } from '../lib/routes'

export type AgentStep = 'start' | 'end' | 'retry'

export interface AgentEvent {
  name: string
  step: AgentStep
  scenario?: string | null
}
export interface TokenEvent {
  text: string
}
export type CitationType = 'target' | 'control' | 'evidence' | 'audit'
export interface Citation {
  type: CitationType
  id: string
  title: string
}
export type ProposalKind = 'task' | 'evidence_link'
export interface ProposalSummary {
  target_code?: string | null
  control_code?: string | null
  evidence_code?: string | null
  title?: string | null
  due_date?: string | null
}
export interface ProposalEvent {
  proposal_id: string
  kind: ProposalKind
  summary?: ProposalSummary
  status?: string
  expires_at?: string | null
  notice?: string
}
export interface DoneEvent {
  message_id: string
  scenario?: string | null
  citation_count?: number
  first_token_ms?: number | null
  coverage?: { requested: number; failed: string[] }
  answer_source?: 'model' | 'model_annotated' | 'code'
  annotated?: boolean
  code_notices?: string[]
}
export interface ErrorEvent {
  code: string
  message: string
  retryable: boolean
}

export type CopilotEvent =
  | { type: 'agent'; data: AgentEvent }
  | { type: 'token'; data: TokenEvent }
  | { type: 'citation'; data: Citation }
  | { type: 'proposal'; data: ProposalEvent }
  | { type: 'done'; data: DoneEvent }
  | { type: 'error'; data: ErrorEvent }

const EVENT_NAMES = ['agent', 'token', 'citation', 'proposal', 'done', 'error']

/** SSE 메시지 → 이벤트. 모르는 이름이나 깨진 JSON은 무시한다(null). */
export function toCopilotEvent(msg: { event: string; data: string }): CopilotEvent | null {
  if (!EVENT_NAMES.includes(msg.event)) return null
  try {
    const data: unknown = JSON.parse(msg.data)
    if (typeof data !== 'object' || data === null) return null
    return { type: msg.event, data } as CopilotEvent
  } catch {
    return null
  }
}

export interface CopilotSessionInfo {
  session_id: string
  view: Record<string, string>
  started_at: string
}

export const createCopilotSession = (view?: ScreenView) =>
  apiFetch<CopilotSessionInfo>('/copilot/sessions', { method: 'POST', json: view ? { view } : {} })

/** 질문을 보내고 이벤트를 하나씩 콜백으로 넘긴다. 스트림이 끝나면 resolve. 취소하면 AbortError. */
export async function streamCopilotMessage(
  sessionId: string,
  body: { question: string; view?: ScreenView },
  onEvent: (event: CopilotEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const res = await apiFetchStream(`/copilot/sessions/${encodeURIComponent(sessionId)}/messages`, {
    method: 'POST',
    json: body,
    headers: { Accept: 'text/event-stream' },
    signal,
  })
  if (!res.body) throw new ApiRequestError(0, 'stream_closed', '연결이 끊겼습니다', null)
  await readSseStream(res.body, (msg) => {
    const ev = toCopilotEvent(msg)
    if (ev) onEvent(ev)
  })
}

// ---- 제안 ----
export interface ProposalView {
  proposal_id: string
  kind: ProposalKind
  status: 'pending' | 'accepted' | 'rejected' | 'expired'
  reason?: string | null
  summary: ProposalSummary
  target_code: string | null
  control_code: string | null
  evidence_code: string | null
  expires_at: string | null
  result_id: string | null
  result_type: string | null
}

export const decideProposal = (proposalId: string, decision: 'accept' | 'reject') =>
  apiFetch<ProposalView>(`/copilot/proposals/${encodeURIComponent(proposalId)}/decision`, {
    method: 'POST',
    json: { decision },
  })

export const getProposal = (proposalId: string) =>
  apiFetch<ProposalView>(`/copilot/proposals/${encodeURIComponent(proposalId)}`)

export const listSessionProposals =(sessionId: string) =>
  apiFetch<{ items: ProposalView[] }>(
    `/copilot/sessions/${encodeURIComponent(sessionId)}/proposals`,
  )

// ---- 피드백 ----
export const FEEDBACK_REASON_MAX = 500

export const sendFeedback = (messageId: string, rating: 'up' | 'down', reason?: string) =>
  apiFetch<{ feedback_id: string; rating: 'up' | 'down'; reason: string | null; updated: boolean }>(
    `/copilot/messages/${encodeURIComponent(messageId)}/feedback`,
    { method: 'POST', json: reason ? { rating, reason } : { rating } },
  )

export interface FeedbackItem {
  feedback_id: string
  message_id: string
  rating: 'up' | 'down'
  reason: string | null
  member_id: string | null
  created_at: string
  request_id: string | null
  scenario: string | null
  answer_source: string | null
  question: string | null
  answer: string | null
}
export interface FeedbackList {
  days: number
  total: number
  up_count: number
  down_count: number
  items: FeedbackItem[]
}

export const listFeedback = (query: {
  days?: number
  rating?: 'up' | 'down' | ''
  limit?: number
  offset?: number
}) => apiFetch<FeedbackList>('/copilot/feedback', { query })
