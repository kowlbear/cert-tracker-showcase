import { useAuthConfig } from '../lib/authConfig'

/**
 * 사내 설치판 안내 띠. GET /auth/config 의 demo_notice 가 참일 때만 그린다.
 * 닫기 버튼이 없고, 설정이 거짓이거나 조회에 실패하면 아무것도 그리지 않는다.
 */
export function DemoNotice() {
  const { state } = useAuthConfig()
  if (state.status !== 'ready' || state.config.demo_notice !== true) return null
  return (
    <div className="demo-notice" role="note" aria-label="데모 안내">
      목업 데이터 · 데모 전용 · 실제 자료를 입력하지 마세요
    </div>
  )
}
