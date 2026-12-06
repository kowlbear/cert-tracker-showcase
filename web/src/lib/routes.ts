// 화면 경로 규칙. 코파일럿 근거 칩(target·control)이 이동할 경로도 여기서 만든다(M11c).

const enc = encodeURIComponent

export const paths = {
  login: '/login',
  invite: '/invite',
  authCallback: '/auth/callback',
  dashboard: '/',
  products: '/products',
  product: (productCode: string) => `/products/${enc(productCode)}`,
  targetNew: '/targets/new',
  target: (targetCode: string) => `/targets/${enc(targetCode)}`,
  /** 목표 안의 요구사항. 목표를 모르면 카탈로그 요구사항 화면. */
  control: (controlCode: string, targetCode?: string) =>
    targetCode
      ? `/targets/${enc(targetCode)}/controls/${enc(controlCode)}`
      : `/controls/${enc(controlCode)}`,
  evidenceList: '/evidence',
  evidence: (evidenceCode: string) => `/evidence/${enc(evidenceCode)}`,
  audit: '/audit',
  approvals: '/audit/approvals',
  copilotFeedback: '/copilot/feedback',
  catalog: '/catalog',
  operator: '/operator',
  developer: '/developer',
}

export type ScreenPage =
  | 'login'
  | 'invite'
  | 'dashboard'
  | 'product_list'
  | 'product'
  | 'target_new'
  | 'target_detail'
  | 'control_detail'
  | 'catalog'
  | 'evidence_list'
  | 'evidence_detail'
  | 'audit'
  | 'approvals'
  | 'feedback'
  | 'operator'
  | 'developer'

/** 코파일럿 요청에 붙는 화면 문맥. 업무 코드로 보낸다(agent-copilot-spec 6.3). */
export interface ScreenView {
  page: ScreenPage
  target_code?: string
  product_code?: string
  control_code?: string
}

function dec(value: string): string {
  try {
    return decodeURIComponent(value)
  } catch {
    return value
  }
}

/** 경로에서 화면 문맥을 뽑는다(순수 함수). */
export function viewFromPath(pathname: string): ScreenView {
  const seg = pathname.split('/').filter(Boolean).map(dec)
  if (seg.length === 0) return { page: 'dashboard' }
  switch (seg[0]) {
    case 'login':
      return { page: 'login' }
    case 'invite':
      return { page: 'invite' }
    case 'products':
      return seg[1] ? { page: 'product', product_code: seg[1] } : { page: 'product_list' }
    case 'targets':
      if (seg[1] === 'new') return { page: 'target_new' }
      if (seg[2] === 'controls' && seg[3])
        return { page: 'control_detail', target_code: seg[1], control_code: seg[3] }
      return seg[1] ? { page: 'target_detail', target_code: seg[1] } : { page: 'dashboard' }
    case 'controls':
      return seg[1] ? { page: 'control_detail', control_code: seg[1] } : { page: 'catalog' }
    case 'catalog':
      return { page: 'catalog' }
    case 'evidence':
      // 화면 문맥은 target_code·product_code·control_code만 싣는다(증적 코드는 경로에서 알 수 있다)
      return seg[1] ? { page: 'evidence_detail' } : { page: 'evidence_list' }
    case 'audit':
      return seg[1] === 'approvals' ? { page: 'approvals' } : { page: 'audit' }
    case 'copilot':
      return { page: 'feedback' }
    case 'operator':
      return { page: 'operator' }
    case 'developer':
      return { page: 'developer' }
    default:
      return { page: 'dashboard' }
  }
}
