// 코파일럿 패널의 이동·문구 규칙. 근거 칩 이동 규칙은 citationPath 한 곳에 모은다.
import type { Citation, ProposalView } from '../api/copilot'
import { paths, type ScreenView } from './routes'

/** 증적 id의 버전 꼬리(공백 뒤 " v2")를 뗀 코드. "EV-DEV2"처럼 공백 없는 것은 그대로. */
export function stripVersionTail(id: string): string {
  return id.trim().replace(/\s+v\d+$/i, '')
}

/**
 * 근거 칩이 이동할 내부 경로. 외부 URL은 만들지 않는다. 모르는 type이면 null(링크로 만들지 않는다).
 * view는 질문을 보낼 때의 화면 문맥이어야 한다(지금 화면이 아니다).
 * 감사 근거는 회사 admin이면 감사 로그, 아니면 누구나 볼 수 있는 승인 이력으로 보낸다.
 */
export function citationPath(c: Citation, view?: ScreenView, isAdmin = true): string | null {
  switch (c.type) {
    case 'target':
      return paths.target(c.id)
    case 'control':
      return paths.control(c.id, view?.target_code)
    case 'evidence':
      return paths.evidence(stripVersionTail(c.id))
    case 'audit':
      return isAdmin ? paths.audit : paths.approvals
    default:
      return null
  }
}

export const CITATION_TYPE_LABEL: Record<string, string> = {
  target: '목표',
  control: '요구사항',
  evidence: '증적',
  audit: '감사',
}

/** 칩 문구: 명세 4장·9장의 코드 표기 `[유형 id]`. 모르는 유형은 "근거". */
export function citationChipText(c: Citation): string {
  const label = CITATION_TYPE_LABEL[c.type] ?? '근거'
  const id = c.type === 'evidence' ? stripVersionTail(c.id) : c.id
  return `[${label} ${id}]`
}

/** 커버리지 실패(도구 이름)의 한국어 라벨. */
const TOOL_LABEL: Record<string, string> = {
  get_overview: '현황',
  get_target_progress: '목표 진척',
  list_gaps: '갭',
  get_control: '요구사항',
  search_controls: '요구사항 검색',
  search_evidence: '증적 검색',
  get_evidence_links: '증적 연결',
  get_audit_trail: '승인 이력',
  list_deadlines: '기한',
}
export function toolLabel(name: string): string {
  return TOOL_LABEL[name] ?? '일부 조회'
}

/** 제안 반영 결과로 이동할 경로. */
export function proposalResultPath(p: ProposalView): string | null {
  if (p.kind === 'task' && p.control_code && p.target_code)
    return paths.control(p.control_code, p.target_code)
  if (p.kind === 'evidence_link' && p.evidence_code) return paths.evidence(p.evidence_code)
  return null
}

export interface QuickQuestion {
  key: 'S1' | 'S2' | 'S3' | 'S5'
  label: string
  question: string
  disabled?: boolean
  hint?: string
}

/** 빠른 질문 4개(시나리오 S1·S2·S3·S5). 화면 문맥에 목표·요구사항이 있으면 문구에 넣는다. */
export function quickQuestions(view: ScreenView): QuickQuestion[] {
  const t = view.target_code
  const c = view.control_code
  return [
    {
      key: 'S1',
      label: '현황 요약',
      question: t ? `${t} 인증 진행 상황 요약해줘` : '우리 회사 인증 진행 상황 요약해줘',
    },
    {
      key: 'S2',
      label: '이번 달 우선순위',
      question: t
        ? `${t}에서 이번 달 안에 꼭 끝내야 할 것 우선순위 매겨줘`
        : '이번 달 안에 꼭 끝내야 할 것 우선순위 매겨줘',
    },
    {
      key: 'S3',
      label: '이 요구사항 설명',
      question: c ? `${c}는 어떤 증적을 준비해야 해?` : '',
      disabled: !c,
      hint: c ? undefined : '요구사항 화면에서 쓸 수 있습니다',
    },
    {
      key: 'S5',
      label: '심사 대비',
      question: t ? `${t} 심사 준비 상태 점검해줘` : '다음 심사 준비 상태 점검해줘',
    },
  ]
}

const PAGE_LABEL: Record<string, string> = {
  dashboard: '대시보드',
  product_list: '제품 목록',
  product: '제품',
  target_new: '인증 목표 만들기',
  target_detail: '인증 목표',
  control_detail: '요구사항',
  catalog: '카탈로그',
  evidence_list: '증적 목록',
  evidence_detail: '증적',
  audit: '감사 로그',
  approvals: '승인 이력',
  feedback: '피드백 검토',
  operator: '운영자',
  developer: 'developer',
  login: '로그인',
  invite: '초대',
}

/** 입력창 근처에 작게 보여 줄 "무엇이 첨부되는지". */
export function describeView(view: ScreenView): string {
  const parts = [PAGE_LABEL[view.page] ?? view.page]
  if (view.target_code) parts.push(`목표 ${view.target_code}`)
  if (view.product_code) parts.push(`제품 ${view.product_code}`)
  if (view.control_code) parts.push(`요구사항 ${view.control_code}`)
  return parts.join(' · ')
}

export const AGENT_LABEL: Record<string, string> = {
  router: '질문 분석',
  gather: '데이터 조회',
  s1_briefing: '답변 작성(현황 브리핑)',
  s2_gaps: '답변 작성(갭 분석)',
  s3_explain: '답변 작성(요구사항 해설)',
  s4_evidence: '답변 작성(증적 재사용)',
  s5_audit: '답변 작성(심사 대비)',
  critic: '근거 검증',
  responder: '정리',
}

export function agentLabel(name: string): string {
  return AGENT_LABEL[name] ?? name
}

export const ERROR_MESSAGE: Record<string, string> = {
  LLM_UNAVAILABLE: 'AI 모델을 잠시 사용할 수 없습니다.',
  LLM_TIMEOUT: 'AI 응답 시간이 초과되었습니다.',
  TOOL_FAILED: '회사 데이터를 조회하지 못했습니다.',
  INTERNAL: '답변을 만드는 중 오류가 발생했습니다.',
  stream_closed: '연결이 끊겼습니다.',
  network_error: '서버에 연결할 수 없습니다.',
}

export function errorMessage(code: string, fallback: string): string {
  return ERROR_MESSAGE[code] ?? fallback
}

/** 제안 확인 API 오류 코드별 안내. */
export function decisionErrorMessage(status: number, code: string): string {
  if (code === 'proposal_already_decided') return '이미 처리된 제안입니다.'
  if (code === 'already_linked') return '이미 연결되어 있어 반영하지 않았습니다.'
  if (code === 'proposal_expired') return '제안이 만료되어 반영하지 않았습니다.'
  if (code === 'invalid_proposal') return '제안 내용이 올바르지 않아 반영하지 않았습니다.'
  if (status === 403) return '이 제안을 확인할 권한이 없습니다.'
  if (status === 404) return '제안을 찾을 수 없습니다.'
  return '제안을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요.'
}
