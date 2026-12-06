import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { acceptInvitation } from '../api/endpoints'
import { ErrorAlert, Field, Loading, useAction } from '../components/common'
import { useAuthConfig } from '../lib/authConfig'
import { startEntraLogin } from '../lib/entraAuth'
import { paths } from '../lib/routes'
import { useSession } from '../lib/session'

/** 초대 메일 링크(/invite?token=...)로 들어와 초대를 수락한다. 토큰은 요청에만 쓰고 저장하지 않는다(Entra 로그인으로 나갔다 돌아오는 동안만 sessionStorage에 둔다). */
export default function AcceptInvite() {
  const [search] = useSearchParams()
  const token = search.get('token') ?? ''
  const navigate = useNavigate()
  const { signIn } = useSession()
  const [name, setName] = useState('')
  const { busy, error, run } = useAction()
  const { state, retry } = useAuthConfig()
  const entra = state.status === 'ready' && state.config.mode === 'entra' ? state.config.entra : null

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (entra) {
      // Entra 모드: 초대받은 이메일 본인임을 Entra 로그인으로 증명한 뒤(돌아오는 화면에서) 수락한다
      await run(() =>
        startEntraLogin(entra, {
          kind: 'invite',
          inviteToken: token,
          displayName: name.trim() || undefined,
        }).catch(() => {
          throw new Error('로그인 화면으로 이동하지 못했습니다. 잠시 뒤 다시 시도하세요.')
        }),
      )
      return
    }
    const res = await run(() => acceptInvitation(token, name.trim()))
    if (res) {
      signIn(res)
      void navigate(paths.dashboard, { replace: true })
    }
  }

  if (!token) {
    return (
      <section aria-labelledby="inv-title" className="card narrow">
        <h1 id="inv-title">초대 수락</h1>
        <p role="alert" className="alert">
          초대 링크가 올바르지 않습니다. 메일의 링크를 다시 열어 주세요.
        </p>
        <Link to={paths.login}>로그인 화면으로</Link>
      </section>
    )
  }
  if (state.status === 'loading') {
    return (
      <section aria-labelledby="inv-title" className="card narrow">
        <h1 id="inv-title">초대 수락</h1>
        <Loading what="로그인 설정을 불러오는 중입니다" />
      </section>
    )
  }
  if (state.status === 'error') {
    return (
      <section aria-labelledby="inv-title" className="card narrow">
        <h1 id="inv-title">초대 수락</h1>
        <ErrorAlert error={state.error} />
        <button type="button" onClick={retry}>
          다시 시도
        </button>
      </section>
    )
  }

  return (
    <section aria-labelledby="inv-title" className="card narrow">
      <h1 id="inv-title">초대 수락</h1>
      {entra && <p className="muted">초대받은 이메일의 회사 계정으로 로그인하면 초대가 수락됩니다.</p>}
      <form onSubmit={submit} className="form">
        <Field label="표시 이름(선택)">
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
        </Field>
        <ErrorAlert error={error} />
        <button type="submit" disabled={busy}>
          {entra ? '회사 계정으로 로그인하고 수락' : '초대 수락'}
        </button>
      </form>
    </section>
  )
}
