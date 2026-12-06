// 답변 한 건(턴)의 상태와 이벤트 반영 규칙. 순수 함수라 컴포넌트 없이 테스트한다.
import type { Citation, CopilotEvent, DoneEvent, ProposalEvent } from '../api/copilot'
import type { ScreenView } from './routes'

export interface StepState {
  name: string
  state: 'running' | 'done'
}

export type TurnStatus = 'streaming' | 'done' | 'error' | 'aborted' | 'disconnected'

export interface Turn {
  id: string
  question: string
  /** 질문을 보낼 때의 화면 문맥. 근거 칩 경로는 지금 화면이 아니라 이것으로 만든다. */
  view: ScreenView
  text: string
  citations: Citation[]
  proposals: ProposalEvent[]
  steps: StepState[]
  /** retry를 받은 뒤 다시 토큰이 오기 전까지 true */
  retrying: boolean
  retryCount: number
  status: TurnStatus
  done?: DoneEvent
  error?: { code: string; message: string; retryable: boolean }
}

export function newTurn(id: string, question: string, view: ScreenView): Turn {
  return {
    id,
    question,
    view,
    text: '',
    citations: [],
    proposals: [],
    steps: [],
    retrying: false,
    retryCount: 0,
    status: 'streaming',
  }
}

export function applyEvent(turn: Turn, ev: CopilotEvent): Turn {
  switch (ev.type) {
    case 'agent': {
      const { name, step } = ev.data
      if (step === 'retry') {
        // 지금까지의 답변·근거를 지운다(재작성 또는 주석본이 다시 스트리밍된다)
        return {
          ...turn,
          text: '',
          citations: [],
          retrying: true,
          retryCount: turn.retryCount + 1,
        }
      }
      const idx = turn.steps.findIndex((s) => s.name === name && s.state === 'running')
      if (step === 'start') {
        return { ...turn, steps: [...turn.steps, { name, state: 'running' }] }
      }
      if (idx === -1) return turn
      const steps = turn.steps.map((s, i) => (i === idx ? { ...s, state: 'done' as const } : s))
      return { ...turn, steps }
    }
    case 'token':
      return { ...turn, text: turn.text + ev.data.text, retrying: false }
    case 'citation':
      return { ...turn, citations: [...turn.citations, ev.data] }
    case 'proposal':
      return { ...turn, proposals: [...turn.proposals, ev.data] }
    case 'done':
      return {
        ...turn,
        status: 'done',
        retrying: false,
        done: ev.data,
        steps: turn.steps.map((s) => ({ ...s, state: 'done' as const })),
      }
    case 'error':
      return { ...turn, status: 'error', retrying: false, error: ev.data }
  }
}

export function runningStep(turn: Turn): string | null {
  for (let i = turn.steps.length - 1; i >= 0; i--) {
    if (turn.steps[i].state === 'running') return turn.steps[i].name
  }
  return null
}
