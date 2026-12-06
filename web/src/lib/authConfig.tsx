import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { getAuthConfig } from '../api/endpoints'
import type { AuthConfig } from '../api/types'

/**
 * 로그인 화면이 쓰는 공개 설정(인증 모드·Entra 공개 식별자). 빌드에 굳히지 않고 API(GET /auth/config)에서 읽는다.
 * 필요한 화면(로그인·초대 수락·로그아웃)이 처음 요청할 때만 한 번 불러온다.
 * 실패는 모두 오류로 남겨 다시 시도하게 한다(web과 API는 함께 배포되므로 대체 경로를 두지 않는다).
 */
export type AuthConfigState =
  | { status: 'loading' }
  | { status: 'ready'; config: AuthConfig }
  | { status: 'error'; error: unknown }

interface Value {
  state: AuthConfigState
  /** 설정을 불러온다(이미 불러왔으면 그대로). 실패하면 던진다. */
  ensure: () => Promise<AuthConfig>
  retry: () => void
}

const Ctx = createContext<Value | null>(null)

export function AuthConfigProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthConfigState>({ status: 'loading' })
  const pending = useRef<Promise<AuthConfig> | null>(null)

  const ensure = useCallback(() => {
    pending.current ??= getAuthConfig()
      .then((config) => {
        setState({ status: 'ready', config })
        return config
      })
      .catch((error: unknown) => {
        pending.current = null
        setState({ status: 'error', error })
        throw error
      })
    return pending.current
  }, [])

  const retry = useCallback(() => {
    pending.current = null
    setState({ status: 'loading' })
    ensure().catch(() => undefined)
  }, [ensure])

  const value = useMemo(() => ({ state, ensure, retry }), [state, ensure, retry])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useAuthConfigEnsure(): Pick<Value, 'ensure'> {
  const v = useContext(Ctx)
  if (!v) throw new Error('AuthConfigProvider 안에서 써야 합니다')
  return v
}

/** 화면이 설정을 쓸 때 부르면 처음 한 번 불러온다. */
export function useAuthConfig(): Pick<Value, 'state' | 'retry'> {
  const v = useContext(Ctx)
  if (!v) throw new Error('AuthConfigProvider 안에서 써야 합니다')
  const { ensure } = v
  useEffect(() => {
    ensure().catch(() => undefined)
  }, [ensure])
  return { state: v.state, retry: v.retry }
}
