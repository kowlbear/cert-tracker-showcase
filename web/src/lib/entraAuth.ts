// Entra External ID(CIAM) 로그인: MSAL Browser의 인증 코드 + PKCE(리디렉트) 흐름.
// 받은 ID 토큰은 API의 Entra 로그인 엔드포인트에 한 번 보내 앱 세션으로 바꾸는 데만 쓴다.
// MSAL의 토큰 캐시는 메모리(memoryStorage)에만 둔다(리디렉트로 페이지가 바뀌면 사라진다). 리디렉트 왕복에 필요한
// 임시 값(state·nonce·PKCE 검증값)은 MSAL 기본대로 sessionStorage에 두고 복귀 처리 때 지워진다. localStorage는 쓰지 않는다.
// 교환이 끝나면 캐시를 비운다(clearEntraCache). 앱은 리프레시 토큰이 필요 없어 offline_access를 요청하지 않는다.
// 토큰·이메일은 콘솔·URL에 남기지 않는다.
import { PublicClientApplication } from '@azure/msal-browser'
import type { EntraPublicConfig } from '../api/types'

const INTENT_KEY = 'ct.entra.intent'
export const CALLBACK_PATH = '/auth/callback'
export const LOGOUT_RETURN_PATH = '/login'

/** 리디렉트로 나갔다 돌아오는 동안 잃지 않아야 하는, 비밀이 아닌 값(어떤 로그인이었는지). */
export type EntraIntent =
  | { kind: 'member' }
  | { kind: 'platform' }
  | { kind: 'invite'; inviteToken: string; displayName?: string }

const redirectUri = () => `${window.location.origin}${CALLBACK_PATH}` // 현재 origin 기준
const logoutUri = () => `${window.location.origin}${LOGOUT_RETURN_PATH}`

let client: { key: string; app: PublicClientApplication } | null = null
let redirectResult: Promise<string | null> | null = null

async function getClient(cfg: EntraPublicConfig): Promise<PublicClientApplication> {
  const key = `${cfg.authority}|${cfg.client_id}`
  if (client?.key === key) return client.app
  const app = new PublicClientApplication({
    auth: {
      clientId: cfg.client_id,
      authority: cfg.authority, // https://<서브도메인>.ciamlogin.com/
      knownAuthorities: [`${cfg.tenant_subdomain}.ciamlogin.com`],
      redirectUri: redirectUri(),
      postLogoutRedirectUri: logoutUri(),
      navigateToLoginRequestUrl: false, // 돌아올 곳은 항상 CALLBACK_PATH 하나(앱 내부 고정 경로)
      OIDCOptions: { defaultScopes: ['openid', 'profile'] }, // 기본값의 offline_access(리프레시 토큰)를 뺀다
    },
    cache: { cacheLocation: 'memoryStorage' },
  })
  await app.initialize()
  client = { key, app }
  return app
}

export function saveIntent(intent: EntraIntent): void {
  try {
    sessionStorage.setItem(INTENT_KEY, JSON.stringify(intent))
  } catch {
    /* 저장소를 못 쓰면 돌아온 뒤 회사 구성원 로그인으로 처리한다 */
  }
}

/** 읽으면서 지운다(한 번만 쓴다). */
export function takeIntent(): EntraIntent {
  try {
    const raw = sessionStorage.getItem(INTENT_KEY)
    sessionStorage.removeItem(INTENT_KEY)
    const v = raw ? (JSON.parse(raw) as EntraIntent) : null
    if (v?.kind === 'platform') return { kind: 'platform' }
    if (v?.kind === 'invite' && typeof v.inviteToken === 'string') return v
  } catch {
    /* 무시 */
  }
  return { kind: 'member' }
}

/** Entra 로그인 화면으로 이동한다(페이지를 떠난다). */
export async function startEntraLogin(cfg: EntraPublicConfig, intent: EntraIntent): Promise<void> {
  const app = await getClient(cfg)
  // 로그아웃 리디렉트가 남긴 interaction 표시는 handleRedirectPromise만 지운다. 리디렉트 응답이 없으면
  // 표시를 지우고 null을 돌려주므로, 그 뒤에야 loginRedirect가 interaction_in_progress로 막히지 않는다.
  await app.handleRedirectPromise().catch(() => null)
  saveIntent(intent)
  try {
    await app.loginRedirect({ scopes: ['openid', 'profile', 'email'] })
  } catch (err) {
    takeIntent() // 시작하지 못했으면 초대 토큰이 든 intent를 남기지 않는다
    throw err
  }
}

/**
 * 리디렉트 복귀 처리. ID 토큰을 돌려주고, 리디렉트로 온 것이 아니면 null.
 * 같은 페이지 로드에서 여러 번 불러도(StrictMode) 한 번만 처리한다. 인증 서버가 오류를 돌려주면 던진다.
 */
export function completeEntraRedirect(cfg: EntraPublicConfig): Promise<string | null> {
  redirectResult ??= getClient(cfg)
    .then((app) => app.handleRedirectPromise())
    .then((res) => (res?.idToken ? res.idToken : null))
  return redirectResult
}

/** 교환이 끝난 뒤(성공·실패 모두) MSAL 캐시를 비운다. 앱 세션만 남긴다. */
export async function clearEntraCache(cfg: EntraPublicConfig): Promise<void> {
  const app = await getClient(cfg)
  await app.clearCache()
}

/** 앱 세션을 끝낸 뒤 Entra 쪽 로그아웃. 계정 힌트 없이 보내고(캐시를 비워 두므로) /login으로 돌아온다. */
export async function entraLogout(cfg: EntraPublicConfig): Promise<void> {
  const app = await getClient(cfg)
  await app.logoutRedirect({ postLogoutRedirectUri: logoutUri() })
}

/** 테스트용: 모듈 상태 초기화. */
export function resetEntraForTests(): void {
  client = null
  redirectResult = null
}
