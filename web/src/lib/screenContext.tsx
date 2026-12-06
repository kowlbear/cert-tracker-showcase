import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { useLocation } from 'react-router'
import { viewFromPath, type ScreenView } from './routes'

interface ScreenContextValue {
  view: ScreenView
  setExtra: (extra: Partial<ScreenView>) => void
}

const ScreenCtx = createContext<ScreenContextValue>({
  view: { page: 'dashboard' },
  setExtra: () => {},
})

/** 화면 문맥 전역 상태. 경로가 바뀌면 갱신되고, 화면이 알게 된 값(예: 목표의 제품 코드)을 덧붙일 수 있다. */
export function ScreenContextProvider({ children }: { children: ReactNode }) {
  const { pathname } = useLocation()
  const [extraState, setExtraState] = useState<{ pathname: string; extra: Partial<ScreenView> }>({
    pathname: '',
    extra: {},
  })
  // 경로가 바뀔 때만 바뀌는 안정된 함수(화면의 effect가 다시 돌며 무한 갱신되지 않게)
  const setExtra = useCallback(
    (e: Partial<ScreenView>) => setExtraState({ pathname, extra: e }),
    [pathname],
  )

  const value = useMemo<ScreenContextValue>(
    () => ({
      // 경로가 바뀌면 이전 화면에서 덧붙인 값은 버린다
      view: {
        ...viewFromPath(pathname),
        ...(extraState.pathname === pathname ? extraState.extra : {}),
      },
      setExtra,
    }),
    [pathname, extraState, setExtra],
  )
  return <ScreenCtx.Provider value={value}>{children}</ScreenCtx.Provider>
}

/** 코파일럿 패널(M11c)이 요청마다 읽는다. */
export function useScreenView(): ScreenView {
  return useContext(ScreenCtx).view
}

/** 화면이 경로에 없는 문맥(제품 코드 등)을 알게 되면 알린다. */
export function useScreenExtra(extra: Partial<ScreenView>): void {
  const { setExtra } = useContext(ScreenCtx)
  const key = JSON.stringify(extra)
  useEffect(() => {
    setExtra(JSON.parse(key) as Partial<ScreenView>)
  }, [key, setExtra])
}
