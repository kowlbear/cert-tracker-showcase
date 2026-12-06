import { useState, type FormEvent } from 'react'
import { Navigate } from 'react-router'
import { ApiRequestError } from '../api/client'
import { loginMember, loginPlatform } from '../api/endpoints'
import type { EntraPublicConfig } from '../api/types'
import { ErrorAlert, Field, Loading, useAction } from '../components/common'
import { useAuthConfig } from '../lib/authConfig'
import { startEntraLogin } from '../lib/entraAuth'
import { paths } from '../lib/routes'
import { useSession } from '../lib/session'

type Tab = 'member' | 'platform'
const UUID_RE = /[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}/g

function homeFor(session: NonNullable<ReturnType<typeof useSession>['session']>): string {
  if (session.kind !== 'platform') return paths.dashboard
  return session.platformRoles.includes('operator') ? paths.operator : paths.developer
}

/** 인증 모드(API 설정)에 따라 Entra 로그인 또는 개발용 로그인을 보여 준다. */
export default function Login() {
  const { session } = useSession()
  const { state, retry } = useAuthConfig()
  if (session) return <Navigate to={homeFor(session)} replace />
  if (state.status === 'loading') {
    return (
      <section aria-labelledby="login-title" className="card narrow">
        <h1 id="login-title">로그인</h1>
        <Loading what="로그인 설정을 불러오는 중입니다" />
      </section>
    )
  }
  if (state.status === 'error') {
    return (
      <section aria-labelledby="login-title" className="card narrow">
        <h1 id="login-title">로그인</h1>
        <ErrorAlert error={state.error} />
        <button type="button" onClick={retry}>
          다시 시도
        </button>
      </section>
    )
  }
  if (state.config.mode === 'entra') {
    return state.config.entra ? (
      <EntraLogin entra={state.config.entra} />
    ) : (
      <section aria-labelledby="login-title" className="card narrow">
        <h1 id="login-title">로그인</h1>
        <p role="alert" className="alert">
          로그인 설정이 아직 준비되지 않았습니다. 관리자에게 문의하세요.
        </p>
      </section>
    )
  }
  return <DevLogin />
}

/** Entra External ID 로그인(AUTH_MODE=entra). 버튼을 누르면 Entra 로그인 화면으로 이동한다. */
function EntraLogin({ entra }: { entra: EntraPublicConfig }) {
  const { busy, error, setError, run } = useAction()

  function start(kind: 'member' | 'platform') {
    setError(null)
    // MSAL 오류는 원인 코드를 화면에 그대로 보여 주지 않는다
    void run(() =>
      startEntraLogin(entra, { kind }).catch(() => {
        throw new Error('로그인 화면으로 이동하지 못했습니다. 잠시 뒤 다시 시도하세요.')
      }),
    )
  }
  function submit(e: FormEvent) {
    e.preventDefault()
    start('member')
  }

  return (
    <section aria-labelledby="login-title" className="card narrow">
      <h1 id="login-title">로그인</h1>
      <p className="muted">회사 계정(Microsoft Entra External ID)으로 로그인합니다.</p>
      <form onSubmit={submit} className="form">
        <ErrorAlert error={error} />
        <button type="submit" disabled={busy}>
          회사 계정으로 로그인
        </button>
      </form>
      <p className="small">
        <button type="button" disabled={busy} onClick={() => start('platform')}>
          플랫폼 계정(운영자·개발자)으로 로그인
        </button>
      </p>
    </section>
  )
}

/** 개발용 로그인(AUTH_MODE=dev). 이메일을 직접 입력한다. */
function DevLogin() {
  const { signIn } = useSession()
  const [tab, setTab] = useState<Tab>('member')
  const [email, setEmail] = useState('')
  const [choices, setChoices] = useState<string[] | null>(null)
  const [orgId, setOrgId] = useState('')
  const { busy, error, setError, run } = useAction()

  async function submit(e: FormEvent) {
    e.preventDefault()
    const trimmed = email.trim()
    if (!trimmed) {
      setError(new Error('이메일을 입력하세요'))
      return
    }
    if (tab === 'member' && choices && !orgId) {
      setError(new Error('회사를 선택하세요'))
      return
    }
    setError(null)
    async function go() {
      try {
        const res =
          tab === 'platform' ? await loginPlatform(trimmed) : await loginMember(trimmed, orgId || undefined)
        signIn(res)
      } catch (err) {
        if (err instanceof ApiRequestError && err.code === 'organization_selection_required') {
          // 서버 메시지에 후보 회사 ID가 들어 있다(회사 이름은 오지 않는다)
          const ids = Array.from(new Set(err.message.match(UUID_RE) ?? []))
          if (ids.length === 0) throw err // 후보를 읽을 수 없으면 서버 메시지를 그대로 보여 준다
          setChoices(ids)
          setOrgId('')
          setError(null)
          return
        }
        throw err
      }
    }
    await run(go)
  }
  function switchTab(next: Tab) {
    setTab(next)
    setChoices(null)
    setOrgId('')
    setError(null)
  }

  return (
    <section aria-labelledby="login-title" className="card narrow">
      <h1 id="login-title">개발용 로그인</h1>
      <div role="tablist" aria-label="계정 종류" className="tabs">
        <button type="button" role="tab" aria-selected={tab === 'member'} onClick={() => switchTab('member')}>
          회사 구성원
        </button>
        <button type="button" role="tab" aria-selected={tab === 'platform'} onClick={() => switchTab('platform')}>
          플랫폼 계정
        </button>
      </div>
      <form onSubmit={submit} className="form" role="tabpanel">
        <Field label="이메일">
          <input
            type="email"
            value={email}
            onChange={(e) => {
              setEmail(e.target.value)
              setChoices(null)
            }}
            autoComplete="off"
          />
        </Field>
        {tab === 'member' && choices && (
          <fieldset>
            <legend>여러 회사에 속해 있습니다. 로그인할 회사를 고르세요</legend>
            {choices.map((id, i) => (
              <label key={id} className="radio">
                <input type="radio" name="org" value={id} checked={orgId === id} onChange={() => setOrgId(id)} />
                회사 {i + 1} ({id})
              </label>
            ))}
          </fieldset>
        )}
        <ErrorAlert error={error} />
        <button type="submit" disabled={busy}>
          로그인
        </button>
      </form>
    </section>
  )
}
