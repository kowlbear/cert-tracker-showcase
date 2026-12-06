import { createContext, useContext, useMemo, type ReactNode } from 'react'
import { listMembers } from '../api/endpoints'
import type { Member } from '../api/types'
import { useQuery } from './useQuery'
import { useSession } from './session'

export const UNKNOWN_MEMBER = '알 수 없는 구성원'
const TOKEN_RE = /\{\{member:([0-9a-fA-F-]{36})\}\}/g

export type MemberNames = ReadonlyMap<string, string>

/** 문장 속 `{{member:UUID}}` 토큰을 이름으로 바꾼다. 모르는 ID는 "알 수 없는 구성원". 화면에서만 쓴다. */
export function replaceMemberTokens(text: string, names: MemberNames): string {
  return text.replace(TOKEN_RE, (_, id: string) => names.get(id.toLowerCase()) ?? UNKNOWN_MEMBER)
}

export function memberNameMap(members: Member[]): Map<string, string> {
  return new Map(members.map((m) => [m.member_id.toLowerCase(), m.display_name]))
}

interface MembersValue {
  members: Member[]
  names: MemberNames
  loaded: boolean
}

const EMPTY: MembersValue = { members: [], names: new Map(), loaded: false }
const MembersCtx = createContext<MembersValue>(EMPTY)

/** 회사 구성원 목록(메모리에만 보관). 플랫폼 계정은 회사 컨텍스트가 없어 조회하지 않는다. */
export function MembersProvider({ children }: { children: ReactNode }) {
  const { session } = useSession()
  const key = session?.kind === 'member' ? `members:${session.token}` : null
  const { data } = useQuery(key, async () => (await listMembers()).items)
  const value = useMemo<MembersValue>(
    () =>
      data ? { members: data, names: memberNameMap(data), loaded: true } : EMPTY,
    [data],
  )
  return <MembersCtx.Provider value={value}>{children}</MembersCtx.Provider>
}

export function useMembers(): MembersValue {
  return useContext(MembersCtx)
}

/** 담당자 표시. 구성원이 없으면 "-", 모르는 ID면 "알 수 없는 구성원". */
export function MemberName({ id }: { id: string | null | undefined }) {
  const { names, loaded } = useMembers()
  if (!id) return <span>-</span>
  if (!loaded) return <span aria-busy="true">…</span>
  return <span>{names.get(id.toLowerCase()) ?? UNKNOWN_MEMBER}</span>
}

/** 토큰이 섞인 문장을 이름으로 치환해 보여 준다(M11c 코파일럿 답변에서도 쓴다). */
export function MemberText({ text }: { text: string }) {
  const { names } = useMembers()
  return <>{replaceMemberTokens(text, names)}</>
}
