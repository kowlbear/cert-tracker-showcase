import { useState, type FormEvent } from 'react'
import { grantOperator, revokeOperator } from '../api/endpoints'
import { ErrorAlert, Field, useAction } from '../components/common'

/** developer 화면: operator 역할 부여·회수. 이메일은 입력한 그대로 요청에만 쓰고 저장하지 않는다. */
export default function Developer() {
  const [email, setEmail] = useState('')
  const [result, setResult] = useState('')
  const { busy, error, setError, run } = useAction()

  async function act(kind: 'grant' | 'revoke') {
    setResult('')
    const target = email.trim()
    if (!target) {
      setError(new Error('이메일을 입력하세요'))
      return
    }
    if (kind === 'grant') {
      const res = await run(() => grantOperator(target))
      if (res) setResult('operator 역할을 부여했습니다')
    } else {
      const res = await run(() => revokeOperator(target))
      if (res) setResult(`operator 역할을 회수했습니다(${res.revoked}건)`)
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    void act('grant')
  }

  return (
    <section aria-labelledby="dev-title" className="card narrow">
      <h1 id="dev-title">operator 역할 관리</h1>
      <form onSubmit={submit} className="form">
        <Field label="대상 이메일">
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" />
        </Field>
        <ErrorAlert error={error} />
        {result && <p role="status">{result}</p>}
        <div className="row">
          <button type="submit" disabled={busy}>
            operator 부여
          </button>
          <button type="button" disabled={busy} onClick={() => void act('revoke')}>
            operator 회수
          </button>
        </div>
      </form>
    </section>
  )
}
