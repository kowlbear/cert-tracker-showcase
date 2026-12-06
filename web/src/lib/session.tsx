import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { setAuthToken, setUnauthorizedHandler } from '../api/client'
import { getMe } from '../api/endpoints'
import type { LoginResponse, Me, OrgRole, PlatformRole } from '../api/types'

/**
 * 세션 보관: 토큰은 메모리에 두고, 새로고침을 견디도록 sessionStorage(탭을 닫으면 사라짐)에 복사한다.
 * 세션·대화·이름·이메일은 localStorage에 두지 않는다(localStorage에는 코파일럿 패널 접힘 여부 플래그만 저장). 이름·이메일은 저장하지 않고 /me 결과를 메모리에만 둔다.
 * 주의: sessionStorage는 같은 출처의 스크립트(XSS)가 읽을 수 있다. 메모리 보관과 달리 새로고침 뒤에도 남는다.
 * 노출 위험은 서버 토큰 만료(기본 8시간, SESSION_TTL_MINUTES)와 nginx의 CSP(script-src 'self')로 줄인다.
 * 운영(Entra) 전환 시 HttpOnly 쿠키 방식으로 바꾸는 것을 검토한다.
 */
const STORAGE_KEY = 'ct.session'

export interface SessionInfo {
  token: string
  kind: 'member' | 'platform'
  orgRole?: OrgRole
  platformRoles: PlatformRole[]
}

const ROLE_RANK: Record<OrgRole, number> = { viewer: 1, editor: 2, admin: 3 }

function loadStored(): SessionInfo | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as SessionInfo
    return typeof parsed.token === 'string' ? parsed : null
  } catch {
    return null
  }
}

function store(info: SessionInfo | null): void {
  try {
    if (info) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(info))
    else sessionStorage.removeItem(STORAGE_KEY)
  } catch {
    /* 저장소를 못 써도 메모리 세션은 동작한다 */
  }
}

export function sessionFromLogin(res: LoginResponse): SessionInfo {
  return {
    token: res.access_token,
    kind: res.platform_roles ? 'platform' : 'member',
    orgRole: res.org_role,
    platformRoles: res.platform_roles ?? [],
  }
}

interface SessionValue {
  session: SessionInfo | null
  me: Me | null
  /** 회사 역할이 required 이상인가(서버 권한의 편의 반영일 뿐) */
  canOrg: (required: OrgRole) => boolean
  hasPlatformRole: (role: PlatformRole) => boolean
  isMockOrg: boolean
  signIn: (res: LoginResponse) => void
  signOut: () => void
}

const SessionCtx = createContext<SessionValue | null>(null)

/** 파일럿 목업 회사 식별: 조직 이름에 "목업"이 들어 있으면 목업 회사로 본다(pilot_seed의 '파일럿 회사 (목업)'). */
export function isMockOrganizationName(name: string | undefined): boolean {
  return !!name && name.includes('목업')
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<SessionInfo | null>(() => {
    const stored = loadStored()
    setAuthToken(stored?.token ?? null)
    return stored
  })
  const [me, setMe] = useState<Me | null>(null)

  const signOut = useCallback(() => {
    setAuthToken(null)
    store(null)
    setSession(null)
    setMe(null)
  }, [])

  const signIn = useCallback((res: LoginResponse) => {
    const info = sessionFromLogin(res)
    setAuthToken(info.token)
    store(info)
    setMe(null)
    setSession(info)
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(signOut)
    return () => setUnauthorizedHandler(null)
  }, [signOut])

  const token = session?.token ?? null
  useEffect(() => {
    if (!token) return
    let cancelled = false
    getMe()
      .then((m) => {
        if (!cancelled) setMe(m)
      })
      .catch(() => {
        /* 401이면 클라이언트가 이미 세션을 비운다 */
      })
    return () => {
      cancelled = true
    }
  }, [token])

  const value = useMemo<SessionValue>(
    () => ({
      session,
      me,
      // 권한 표시는 /me의 현재 값을 우선한다(로그인 이후 역할이 바뀔 수 있다). /me 전에는 로그인 응답 값을 쓴다.
      canOrg: (required) => {
        const role = me?.kind === 'member' ? me.org_role : session?.orgRole
        return session?.kind === 'member' && !!role && ROLE_RANK[role] >= ROLE_RANK[required]
      },
      hasPlatformRole: (role) =>
        (me?.kind === 'platform' ? me.platform_roles : (session?.platformRoles ?? [])).includes(role),
      isMockOrg: me?.kind === 'member' && isMockOrganizationName(me.organization.name),
      signIn,
      signOut,
    }),
    [session, me, signIn, signOut],
  )
  return <SessionCtx.Provider value={value}>{children}</SessionCtx.Provider>
}

export function useSession(): SessionValue {
  const v = useContext(SessionCtx)
  if (!v) throw new Error('SessionProvider 안에서 써야 합니다')
  return v
}
