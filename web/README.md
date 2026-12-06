# web

React + TypeScript + Vite. 화면 규칙은 `DESIGN.md`, 규칙 요약은 `.claude/rules/web.md`.

```bash
npm run lint && npm test && npx tsc -b --noEmit
```

## 로그인 설정이 전달되는 방식

같은 이미지를 로컬(`AUTH_MODE=dev`)과 Azure(`AUTH_MODE=entra`)에서 쓰므로 인증 모드·Entra 값은 **빌드에 굳히지 않는다**.
로그인·초대 수락·로그아웃 화면이 처음 필요할 때 `GET /api/v1/auth/config`(인증 없음, nginx가 `/api`를 api로 넘긴다)를 한 번 읽는다.

```json
{ "mode": "entra", "entra": { "tenant_subdomain": "<서브도메인>", "client_id": "<클라이언트 ID>", "authority": "https://<서브도메인>.ciamlogin.com/" } }
```

- dev 모드는 `{ "mode": "dev", "entra": null }`. 서명 키·테넌트 ID·발급자·JWKS 주소는 응답에 없다(공개 식별자만).
- 응답에 `Cache-Control: no-store`가 붙는다. 실패는 모두 오류와 [다시 시도]를 보여 준다(web과 API는 함께 배포되므로 dev로 대체하지 않는다).
- 값의 출처는 API의 `ENTRA_TENANT_SUBDOMAIN`, `ENTRA_CLIENT_ID`(쉼표 목록이면 첫 값)다(`infra/DEPLOY.md` 2.1.1). web 쪽에 따로 넣을 값은 없다.
- nginx CSP의 `connect-src`에 `https://*.ciamlogin.com`을 허용했다(MSAL이 메타데이터·토큰 엔드포인트를 fetch로 부른다). 로그인 화면 이동은 페이지 이동이라 CSP의 영향을 받지 않는다. 후속: 와일드카드 대신 테넌트 하나(`https://<서브도메인>.ciamlogin.com`)로 좁히려면 web 컨테이너 시작 시 envsubst로 서브도메인을 넣어야 하고, 그러려면 web 컨테이너에 Entra 서브도메인 환경 변수를 주는 인프라 변경(`infra/modules/apps.bicep`)이 필요해 이번에는 하지 않았다.

## Entra 로그인 흐름 (`src/lib/entraAuth.ts`)

`@azure/msal-browser` 4.30.0(고정)의 인증 코드 + PKCE 리디렉트.

1. [회사 계정으로 로그인] → `loginRedirect({scopes: [openid, profile, email]})`. 돌아와서 이어 갈 일(회사 로그인·플랫폼 로그인·초대 수락)을 `sessionStorage`의 `ct.entra.intent`에 적어 둔다(토큰 아님. 초대 수락이면 초대 토큰이 들어가며 복귀 후 바로 지운다).
2. Entra가 `redirectUri = <현재 origin>/auth/callback`으로 돌려보낸다. `EntraCallback` 화면이 `handleRedirectPromise()`로 **ID 토큰**을 받는다(state·nonce·PKCE 검증은 MSAL 기본).
3. ID 토큰을 API에 한 번 보낸다: `POST /auth/entra/login`(회사), `/auth/entra/login/platform`(플랫폼), `POST /invitations/accept`(`id_token` 필드). 응답의 앱 세션 토큰만 이후에 쓴다(기존 `ct.session`, sessionStorage).
4. 토큰·이메일은 콘솔·URL·localStorage에 두지 않는다(아래 "토큰 취급"). 돌아갈 곳은 앱 내부의 고정 경로뿐이라 오픈 리디렉트가 없다.
5. 실패(취소 포함)는 Entra·MSAL 오류 코드를 숨기고 한국어 문구와 [로그인 화면으로 돌아가 다시 시도]를 보여 준다. API 오류는 `request_id`를 함께 보여 준다.

### 여러 회사에 속한 계정 (미해결)

entra 모드의 409 응답(`organization_selection_required`)에는 후보 회사 ID가 없다(`auth_service._login_by_email`의 `reveal_candidates=False`). 그래서 화면에서 고르게 할 수 없고, 안내 문구만 보여 준다("관리자에게 문의"). 해결하려면 API가 entra 모드에서도 후보를 돌려줘야 한다(토큰이 이메일을 증명하므로 노출해도 되는지 api-engineer 결정 필요). 후보를 받으면 `EntraCallback`이 ID 토큰을 메모리에 쥐고 `organization_id`를 붙여 다시 보내는 방식으로 이어 붙일 수 있다.

### 토큰 취급

- MSAL 토큰 캐시는 `cacheLocation: 'memoryStorage'`다. ID 토큰(과 있다면 다른 토큰)은 메모리에만 있고 페이지가 바뀌면 사라진다. 리디렉트 왕복에 필요한 임시 값(state·nonce·PKCE 검증값, interaction 표시)은 MSAL의 `temporaryCacheLocation` 기본값인 sessionStorage에 두고 복귀 처리 때 지워진다. 설치된 소스(`BrowserCacheManager`)에서 임시 값이 영구 캐시 설정과 별개 저장소를 쓰는 것을 확인했다. 실제 리디렉트 왕복은 테넌트 없이 확인하지 못했다.
- ID 토큰을 API에 보내 앱 세션을 받은 뒤(성공·실패 모두) `clearCache()`로 MSAL 캐시를 비운다. 그래서 API가 401로 앱 세션을 끊는 때에도 MSAL 쪽에 남은 토큰이 없다.
- `offline_access`는 요청하지 않는다(`OIDCOptions.defaultScopes = [openid, profile]`). 앱은 리프레시 토큰이 필요 없다.
- `ct.entra.intent`(초대 토큰이 들어갈 수 있음)는 복귀 처리를 시작할 때 읽자마자 지우고, `loginRedirect`가 실패하면 그 자리에서 지운다.
- 다시 로그인하기 전에 `handleRedirectPromise()`를 먼저 부른다. 로그아웃 리디렉트가 남긴 interaction 표시는 이 호출만 지우므로, 없으면 같은 탭 재로그인이 `interaction_in_progress`로 막힌다.

### 로그아웃 범위

[로그아웃]은 (1) 앱 세션을 즉시 지우고, (2) entra 모드면 계정 힌트 없이 `logoutRedirect({postLogoutRedirectUri})`로 Entra 로그아웃으로 보낸 뒤 `<origin>/login`으로 돌아온다(MSAL 캐시를 이미 비워 두므로 계정을 넘기지 않는다. 계정 선택 화면이 나올 수 있다). Entra 로그아웃이 실패해도 앱은 이미 로그아웃된 상태다. dev 모드는 MSAL을 쓰지 않는다.

## Entra 앱 등록에 넣을 값 (사람이 포털에서 입력)

- 플랫폼: **단일 페이지 애플리케이션(SPA)**. 암호(클라이언트 시크릿) 없음.
- 리디렉션 URI: `https://<web 주소>/auth/callback` (로컬 확인용으로 `http://localhost:<포트>/auth/callback`을 따로 추가할 수 있다).
- 로그아웃 후 리디렉션 URI: `https://<web 주소>/login`.
- 권한: `openid`, `profile`, `email`(위임).
- 토큰에 `email` 클레임이 들어가야 한다. API는 이 클레임으로 구성원을 대조한다. 사용자 흐름에서 이메일 주소를 수집·토큰에 포함하도록 구성한다(포털 설정이며 아직 확인하지 못했다).
- ID 토큰의 `aud`가 앱의 클라이언트 ID여야 한다(API의 `ENTRA_CLIENT_ID`와 같아야 함).

## 실제 테넌트 없이 확인하지 못한 것

- 실제 CIAM authority(`https://<서브도메인>.ciamlogin.com/`)에서 MSAL의 `knownAuthorities`·메타데이터 조회가 동작하는지, 그리고 `connect-src` 허용(`*.ciamlogin.com`)만으로 충분한지(다른 호스트를 부르면 CSP가 막는다).
- 리디렉트 왕복(복귀 URL의 `#code=`·state 처리), 취소·오류 때 돌아오는 모양, 한국어 안내 문구가 실제 오류에 맞는지.
- ID 토큰에 `email` 클레임이 실제로 오는지, API 검증(iss·aud·tid)이 실제 토큰과 맞는지(API 쪽 미검증 목록과 같다).
- 로그아웃 리디렉트와 단일 로그아웃 동작, 등록한 로그아웃 URI와의 일치.
- 한 이메일이 여러 회사에 속한 계정의 로그인(위 "미해결").
- 지금까지의 테스트는 MSAL을 가짜로 바꿔 흐름·요청 모양·저장 위치를 고정한 것이다.
