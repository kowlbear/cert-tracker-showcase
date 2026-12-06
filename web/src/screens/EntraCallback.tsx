import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { ApiRequestError, describeError } from '../api/client'
import { acceptInvitation, loginEntra } from '../api/endpoints'
import type { LoginResponse } from '../api/types'
import { ErrorAlert, Loading } from '../components/common'
import { useAuthConfig } from '../lib/authConfig'
import { clearEntraCache, completeEntraRedirect, takeIntent } from '../lib/entraAuth'
import { paths } from '../lib/routes'
import { useSession } from '../lib/session'

/** 화면에 보여 줄 실패. MSAL·Entra 오류 코드는 보여 주지 않고, API 오류는 request_id를 붙여 보여 준다. */
function failure(err: unknown): unknown {
  if (err instanceof ApiRequestError) {
    if (err.code === 'organization_selection_required') {
      // API가 후보 회사를 알려 주지 않아(entra 모드) 이 화면에서 고를 수 없다.
      return new ApiRequestError(
        err.status,
        err.code,
        '이 계정은 여러 회사에 속해 있어 지금은 로그인할 수 없습니다. 관리자에게 문의하세요.',
        err.requestId,
      )
    }
    return err
  }
  return new Error(
    '로그인하지 못했습니다. 로그인을 취소했거나 인증에 실패했을 수 있습니다. 다시 시도하세요.',
  )
}

function homeFor(res: LoginResponse): string {
  if (!res.platform_roles) return paths.dashboard
  return res.platform_roles.includes('operator') ? paths.operator : paths.developer
}

/**
 * Entra 로그인 리디렉트 복귀 지점(/auth/callback).
 * MSAL이 받은 ID 토큰을 API에 한 번 보내 앱 세션으로 바꾸고, 그 뒤에는 앱 세션만 쓴다.
 * 토큰은 화면·URL·로그에 남기지 않는다.
 */
export default function EntraCallback() {
  const { state, retry } = useAuthConfig()
  const { signIn } = useSession()
  const navigate = useNavigate()
  const [error, setError] = useState<unknown>(null)
  const started = useRef(false)

  useEffect(() => {
    if (state.status !== 'ready' || started.current) return
    const { config } = state
    if (config.mode !== 'entra' || !config.entra) {
      void navigate(paths.login, { replace: true })
      return
    }
    started.current = true
    const entra = config.entra
    const intent = takeIntent() // 결과와 무관하게 시작하자마자 꺼내 지운다(초대 토큰이 남지 않게)
    async function finish() {
      try {
        const idToken = await completeEntraRedirect(entra)
        if (!idToken) {
          void navigate(paths.login, { replace: true }) // 리디렉트로 온 것이 아니다
          return
        }
        const res =
          intent.kind === 'invite'
            ? await acceptInvitation(intent.inviteToken, intent.displayName, idToken)
            : await loginEntra(idToken, intent.kind)
        signIn(res)
        void navigate(homeFor(res), { replace: true })
      } catch (err) {
        setError(failure(err))
      } finally {
        await clearEntraCache(entra).catch(() => undefined) // 토큰을 앱 세션으로 바꿨으면 MSAL 캐시는 비운다
      }
    }
    void finish()
  }, [state, signIn, navigate])

  if (state.status === 'error') {
    return (
      <section aria-labelledby="cb-title" className="card narrow">
        <h1 id="cb-title">로그인 처리</h1>
        <ErrorAlert error={state.error} />
        <button type="button" onClick={retry}>
          다시 시도
        </button>
      </section>
    )
  }
  if (error) {
    return (
      <section aria-labelledby="cb-title" className="card narrow">
        <h1 id="cb-title">로그인하지 못했습니다</h1>
        <p role="alert" className="alert">
          {describeError(error)}
        </p>
        <Link to={paths.login}>로그인 화면으로 돌아가 다시 시도</Link>
      </section>
    )
  }
  return (
    <section aria-labelledby="cb-title" className="card narrow">
      <h1 id="cb-title">로그인 처리</h1>
      <Loading what="로그인 처리 중입니다" />
    </section>
  )
}
