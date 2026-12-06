import { useState, type ReactNode } from 'react'
import { Navigate, NavLink, Route, Routes } from 'react-router'
import { DemoNotice } from './components/DemoNotice'
import { CopilotPanel } from './components/copilot/CopilotPanel'
import FeedbackReview from './screens/FeedbackReview'
import { AuthConfigProvider, useAuthConfigEnsure } from './lib/authConfig'
import { entraLogout } from './lib/entraAuth'
import { MembersProvider } from './lib/members'
import { paths } from './lib/routes'
import { ScreenContextProvider } from './lib/screenContext'
import { SessionProvider, useSession } from './lib/session'
import Approvals from './screens/Approvals'
import AuditLog from './screens/AuditLog'
import EvidenceDetail from './screens/EvidenceDetail'
import EvidenceList from './screens/EvidenceList'
import Catalog from './screens/Catalog'
import ControlDetail from './screens/ControlDetail'
import Dashboard from './screens/Dashboard'
import EntraCallback from './screens/EntraCallback'
import AcceptInvite from './screens/AcceptInvite'
import Developer from './screens/Developer'
import Login from './screens/Login'
import Operator from './screens/Operator'
import ProductDetail from './screens/ProductDetail'
import Products from './screens/Products'
import TargetDetail from './screens/TargetDetail'
import TargetNew from './screens/TargetNew'

/** 라우터(BrowserRouter·MemoryRouter) 안에서 감싼다. */
export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <AuthConfigProvider>
      <SessionProvider>
        <ScreenContextProvider>
          <MembersProvider>{children}</MembersProvider>
        </ScreenContextProvider>
      </SessionProvider>
    </AuthConfigProvider>
  )
}

function Nav() {
  const { session, me, canOrg, hasPlatformRole, isMockOrg, signOut } = useSession()
  const { ensure } = useAuthConfigEnsure()
  if (!session) return null
  /** 앱 세션을 먼저 끝내고, Entra 모드면 이어서 Entra 로그아웃 페이지로 보낸다(실패해도 앱은 이미 로그아웃). */
  function logout() {
    signOut()
    ensure()
      .then((cfg) => (cfg.mode === 'entra' && cfg.entra ? entraLogout(cfg.entra) : undefined))
      .catch(() => undefined)
  }
  const who =
    me?.kind === 'member'
      ? `${me.display_name} · ${me.organization.name}`
      : me?.kind === 'platform'
        ? me.email
        : ''
  return (
    <header className="topbar">
      <nav aria-label="주 메뉴">
        {session.kind === 'member' && (
          <>
            <NavLink to={paths.dashboard} end>
              대시보드
            </NavLink>
            <NavLink to={paths.products}>제품</NavLink>
            <NavLink to={paths.evidenceList} end>
              증적
            </NavLink>
            <NavLink to={paths.approvals}>승인 이력</NavLink>
            {canOrg('admin') && (
              <NavLink to={paths.audit} end>
                감사 로그
              </NavLink>
            )}
            {canOrg('admin') && <NavLink to={paths.copilotFeedback}>코파일럿 피드백</NavLink>}
            {canOrg('admin') && <NavLink to={paths.targetNew}>인증 목표 만들기</NavLink>}
          </>
        )}
        <NavLink to={paths.catalog}>카탈로그</NavLink>
        {hasPlatformRole('operator') && <NavLink to={paths.operator}>운영자</NavLink>}
        {hasPlatformRole('developer') && <NavLink to={paths.developer}>developer</NavLink>}
      </nav>
      <div className="topbar__who">
        {isMockOrg && <span className="badge">목업 데이터</span>}
        <span className="small">{who}</span>
        <button type="button" onClick={logout}>
          로그아웃
        </button>
      </div>
    </header>
  )
}

function RequireSession({
  children,
  platformRole,
  member,
  admin,
}: {
  children: ReactNode
  platformRole?: 'operator' | 'developer'
  member?: boolean
  admin?: boolean
}) {
  const { session, hasPlatformRole, canOrg } = useSession()
  if (!session) return <Navigate to={paths.login} replace />
  if (member && session.kind !== 'member') return <Navigate to={paths.catalog} replace />
  if (admin && !canOrg('admin')) return <Navigate to={paths.dashboard} replace />
  if (platformRole && !hasPlatformRole(platformRole)) return <Navigate to={paths.catalog} replace />
  return <>{children}</>
}

const PANEL_KEY = 'ct.copilot.open'

function loadPanelOpen(): boolean {
  try {
    return localStorage.getItem(PANEL_KEY) !== '0'
  } catch {
    return true
  }
}

export default function App() {
  const [panelOpen, setPanelOpen] = useState(loadPanelOpen)

  return (
    <>
      <DemoNotice />
      <div className={panelOpen ? 'app' : 'app app--collapsed'}>
      <div className="workspace-col">
        <Nav />
        <main className="workspace" aria-label="업무 화면">
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/auth/callback" element={<EntraCallback />} />
            <Route path="/invite" element={<AcceptInvite />} />
            <Route path="/" element={<RequireSession member><Dashboard /></RequireSession>} />
            <Route path="/products" element={<RequireSession member><Products /></RequireSession>} />
            <Route path="/products/:productCode" element={<RequireSession member><ProductDetail /></RequireSession>} />
            <Route path="/targets/new" element={<RequireSession member><TargetNew /></RequireSession>} />
            <Route path="/targets/:targetCode" element={<RequireSession member><TargetDetail /></RequireSession>} />
            <Route path="/targets/:targetCode/controls/:controlCode" element={<RequireSession member><ControlDetail /></RequireSession>} />
            <Route path="/controls/:controlCode" element={<RequireSession><ControlDetail /></RequireSession>} />
            <Route path="/evidence" element={<RequireSession member><EvidenceList /></RequireSession>} />
            <Route path="/evidence/:evidenceCode" element={<RequireSession member><EvidenceDetail /></RequireSession>} />
            <Route path="/audit" element={<RequireSession member><AuditLog /></RequireSession>} />
            <Route path="/audit/approvals" element={<RequireSession member><Approvals /></RequireSession>} />
            <Route path="/copilot/feedback" element={<RequireSession member admin><FeedbackReview /></RequireSession>} />
            <Route path="/catalog" element={<RequireSession><Catalog /></RequireSession>} />
            <Route path="/operator" element={<RequireSession platformRole="operator"><Operator /></RequireSession>} />
            <Route path="/developer" element={<RequireSession platformRole="developer"><Developer /></RequireSession>} />
            <Route path="*" element={<Navigate to={paths.dashboard} replace />} />
          </Routes>
        </main>
      </div>
      <aside className="copilot" aria-label="인증 코파일럿">
        <div className="copilot__sticky">
          <button
            type="button"
            className="copilot__toggle"
            aria-expanded={panelOpen}
            aria-controls="copilot-body"
            onClick={() =>
              setPanelOpen((open) => {
                try {
                  localStorage.setItem(PANEL_KEY, open ? '0' : '1')
                } catch {
                  /* 저장소를 못 써도 동작한다 */
                }
                return !open
              })
            }
          >
            {panelOpen ? '코파일럿 닫기' : '코파일럿 열기'}
          </button>
          <div id="copilot-body" className="copilot__body" hidden={!panelOpen}>
            <CopilotPanel open={panelOpen} />
          </div>
        </div>
      </aside>
      </div>
    </>
  )
}
