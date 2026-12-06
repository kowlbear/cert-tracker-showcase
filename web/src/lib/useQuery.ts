import { useCallback, useEffect, useRef, useState } from 'react'

export interface QueryState<T> {
  data: T | undefined
  error: unknown
  loading: boolean
  reload: () => void
}

/** 가벼운 서버 상태 조회 훅. key가 바뀌면 다시 불러오고, 늦게 도착한 이전 응답은 버린다. key가 null이면 쉰다. */
export function useQuery<T>(key: string | null, fetcher: () => Promise<T>): QueryState<T> {
  const [state, setState] = useState<{ key: string | null; data?: T; error?: unknown }>({
    key: null,
  })
  const [tick, setTick] = useState(0)
  const fetcherRef = useRef(fetcher)
  useEffect(() => {
    fetcherRef.current = fetcher
  })

  useEffect(() => {
    if (key === null) return
    let cancelled = false
    fetcherRef
      .current()
      .then((data) => {
        if (!cancelled) setState({ key, data })
      })
      .catch((error: unknown) => {
        if (!cancelled) setState({ key, error })
      })
    return () => {
      cancelled = true
    }
  }, [key, tick])

  const reload = useCallback(() => setTick((n) => n + 1), [])
  const settled = state.key === key && key !== null
  return {
    data: settled ? state.data : undefined,
    error: settled ? state.error : undefined,
    loading: key !== null && !(settled && (state.data !== undefined || state.error !== undefined)),
    reload,
  }
}
