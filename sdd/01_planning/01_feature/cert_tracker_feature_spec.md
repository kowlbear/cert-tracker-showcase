# cert_tracker_feature_spec — 인증 트래커 (IEC 62443 모듈 + 인증 코파일럿)

> 출처: `docs/roadmap.md` 9장 Phase 1 백로그·10장 비기능, `tests/demo_scenario.feature`, `agent/agent-copilot-spec.md` 5장 · 계획: `sdd/02_plan/01_feature/cert_tracker_todos.md`
> EARS 5패턴 키워드는 영어(When / While / Where / If…then / shall)로 고정해 기계가 판정한다.
> AC와 테스트는 pytest 마커로 잇는다: `@pytest.mark.ac("AC-TRK-04-1")`. `.agentic-dev/harness.py`가 junit 속성 `ac`를 읽어 `./lab.sh verify` 때 ID별 결과를 `tmp/proof-results.json`에 남긴다. 테스트 이름 규칙(`test_ac_trk_04_1_...`)은 선택이다. 건너뛴 테스트는 통과가 아니다. web(Vitest) 테스트의 AC 수집은 아직 없다(M11c 전에 정한다).
> 기준 데이터: `db/demo_seed.sql`, 기준일 2026-12-10. 기준 수치는 고정이다(CLAUDE.md 절대 규칙 8).
> 이 문서는 수용 기준을 옮겨 적은 것이다. 원본과 다르면 원본이 맞고, 이 문서를 고친다.

## Acceptance Criteria (EARS)

### DEV — 개발 환경

- **AC-DEV-01-1** (Event) When a developer runs `docker compose up` on a clean checkout, the system shall start all services and load the catalog and demo seed without manual steps. — M1, M2, M12
- **AC-DEV-01-2** (Ubiquitous) The api shall answer `GET /healthz` with HTTP 200. — M1
- **AC-DEV-01-3** (Ubiquitous) The api shall return every error as `{code, message, request_id}`. — M1
- **AC-DEV-01-4** (Event) When a request arrives without `X-Request-Id`, the api shall issue one and return it in the response header; when the header is present, the api shall reuse it. — M1
- **AC-DEV-01-5** (Ubiquitous) The web image shall reach the api only through the nginx `/api` proxy configured by `API_BASE_URL` at run time, with no api address fixed at build time. — M1
- **AC-DEV-02-1** (Event) When the acceptance suite runs against the local stack, the system shall pass every scenario in `tests/demo_scenario.feature`. — M12 (Azure dev는 B4)
- **AC-DEV-03-1** (Event) When a developer runs `azd up` with the Bicep templates, the system shall reproduce the Azure environment. — B1 (Phase 1b)
- **AC-DEV-03-2** (Event) When a change is merged, the GitHub Actions pipeline shall deploy it to the Azure dev environment. — B2 (Phase 1b)
- **AC-DEV-02-2** (Ubiquitous) The test suite shall leave the demo seed baseline unchanged after each test (T-SDLA 38.3%·gap 29, T-IS2000-SL2 20.8%·gap 42). — M2

### ACC — 계정·권한·회사 격리

- **AC-ACC-01-1** (Complex: Where + Event) Where `AUTH_MODE=dev`, when a seeded member logs in, the api shall issue a session whose organization and role come only from `resolve_membership`. — M3
- **AC-ACC-01-2** (Ubiquitous) The api shall run every application query as `app_user` with `SET LOCAL app.current_org` set from the session token in the same transaction. — M2, M3
- **AC-ACC-01-3** (Unwanted) If a request body or query parameter names an organization different from the token's, then the api shall ignore it and use the token's organization. — M3
- **AC-ACC-01-4** (Unwanted) If a member requests a row that belongs to another organization by its ID, then the api shall respond 404. — M2, M3, M5
- **AC-ACC-01-5** (Unwanted) If a viewer calls a write endpoint, then the api shall respond 403 and change nothing. — M3
- **AC-ACC-01-6** (Event) When an admin invites a member with a role of admin, editor or viewer, the api shall create a pending invitation and the invitee shall join only by accepting it. — M3
- **AC-ACC-02-1** (Unwanted) If an account without the developer platform role calls an operator-grant endpoint, then the api shall respond 403. — M3
- **AC-ACC-02-2** (Event) When a developer grants or revokes the operator role, the api shall append a `platform_audit_event` row. — M3

### CAT — 카탈로그·기준선

- **AC-CAT-01-1** (Ubiquitous) The catalog shall hold 4-1 practice areas and requirements and 4-2 CR/RE with FR and component type, as original summaries only, with no standard text. — M2, M4
- **AC-CAT-01-2** (Unwanted) If an account without the operator platform role edits the catalog, then the api shall respond 403. — M4
- **AC-CAT-02-1** (Event) When an operator publishes a baseline version, the api shall make it readable by every organization and keep earlier versions unchanged. — M4
- **AC-CAT-02-2** (Unwanted) If an organization tries to modify or delete a baseline item marked locked, then the api shall reject the request; organizations may edit only items they added. Excluding a requirement stays possible only through the reason-and-approval path of TRK-06. — M4

### TRK — 제품·인증 목표·진척

- **AC-TRK-01-1** (Event) When an admin registers product `IS-3000`, the api shall store it in the admin's organization. — M4
- **AC-TRK-01-2** (Event) When an admin uploads a product CSV (schema v1), the api shall report errors per row and importing the same file twice shall create no duplicates. — M4
- **AC-TRK-01-3** (Unwanted) If an admin sets a CRA product class outside `default`·`important_1`·`important_2`·`critical`, or sets a class without a basis, then the api shall reject it; otherwise the api shall record the basis, the deciding member and time, and append a `product.cra_class` audit event with the previous and new values (ADR-016). — 2026-12-03
- **AC-TRK-02-1** (Event) When an admin creates a target from a baseline (for example `T-IS3000-SL2` from 4-2 NDR SL-2), the api shall create every baseline requirement for that target with progress 0.0% and a gap count equal to the number of created requirements. — M4
- **AC-TRK-02-2** (Ubiquitous) The api shall keep certification body, certificate number and validity period on a target. — M4
- **AC-TRK-02-3** (Unwanted) If an admin creates a target whose scheme does not allow the baseline's standard or the target level (for example ISASecure SDLA with 4-1 ML-1, or TÜV SÜD self-certification `TUVSUD_mark` with 4-1 ML-1), then the api shall reject it with `scheme_mismatch` and store nothing (ADR-016, ADR-017: SDLA minimum ML-2). — 2026-12-03, 2026-12-11
- **AC-TRK-02-4** (Unwanted) If an admin creates or updates a 4-2 or 3-3 target whose scheme requires a prerequisite process certification (ISASecure CSA/SSA) without an ISASecure SDLA 4-1 prerequisite target, or whose scheme requires a 4-1 prerequisite of any scheme (`TUVSUD_mark`) without one, or links a prerequisite that is not a 4-1 target, then the api shall reject it with `prerequisite_required` or `prerequisite_invalid` and store nothing; an existing target that no longer meets the current rules shall be returned with `rule_issues` instead of being blocked (ADR-016, ADR-017). — 2026-12-03, 2026-12-11
- **AC-TRK-03-1** (Event) When an editor updates a requirement's status (one of 4), assignee, due date or sub-tasks, the api shall save the change and append an `audit_event` (출처: roadmap 10장 감사성 — TRK-03 원본 수용 기준에는 없는 보완). — M4
- **AC-TRK-04-1** (Complex: Ubiquitous + seed condition) The api shall read progress and gap numbers only from `v_target_progress` and `v_target_group_progress`; for the demo seed it shall report T-SDLA 38.3%·gap 29 and T-IS2000-SL2 20.8%·gap 42. — M2, M4
- **AC-TRK-04-2** (Ubiquitous) The api shall compute upcoming deadlines from a server-supplied "today" parameter, not from the database clock. — M4
- **AC-TRK-05-1** (Event) When a member opens the SL gap matrix of `T-IS2000-SL2`, the api shall return target SL 2 and achieved SL 1 for each of FR1 to FR7. — M4
- **AC-TRK-05-2** (Event) When a member opens the ML matrix of a 4-1 target, the api shall return target ML and current ML per practice area. — M4
- **AC-TRK-06-1** (Unwanted) If an exclusion request has no reason, then the api shall reject it and store nothing. — M4
- **AC-TRK-06-3** (Unwanted) If a member requests a scope-reduction exclusion (`basis=scope`) on a target whose scheme evaluates every requirement of the target level (ISASecure) or does not confirm scope reduction (`TUVSUD_mark`), then the api shall reject it and store nothing; a not-applicable exclusion stays allowed and its basis is stored (ADR-016, ADR-017). — 2026-12-03, 2026-12-11
- **AC-TRK-06-2** (Event) When an admin approves an exclusion with a reason, the api shall reduce the applicable count of that group by 1, recompute progress, and append request and approval `audit_event` rows. — M4

### EVD — 증적·승인·감사

- **AC-EVD-01-1** (Event) When an editor uploads evidence, the api shall store the file with a version number and its SHA-256. — M5
- **AC-EVD-01-2** (Event) When an editor links one evidence item to several requirements, the api shall keep the N:M links and list them from both sides. — M5
- **AC-EVD-02-1** (Unwanted) If the author of an evidence version tries to approve it under the default organization setting (`allow_self_approval=false`), then the database shall reject the approval. — M2, M5
- **AC-EVD-02-2** (Event) When a different member with approval rights approves submitted evidence, the api shall set its status to `approved`, record the reviewer's comment, and leave submit and approve `audit_event` rows in that order. — M5
- **AC-EVD-02-3** (Unwanted) If anyone changes the file path or hash of an approved evidence version, then the database shall reject the change; changes shall arrive only as a new version. — M2, M5
- **AC-EVD-02-4** (Event) When evidence linked to requirements is approved, the api shall report the approved-evidence count of each linked requirement increased by 1, while the target's progress and gap numbers stay as computed from requirement status alone (G1, 2026-11-29). — M5, M12
- **AC-EVD-03-1** (Ubiquitous) The `audit_event` table shall accept inserts only; updates and deletes shall be rejected. — M2
- **AC-EVD-03-2** (Event) When an admin runs audit chain verification, the api shall follow the `hash_prev` links in UTC and report the chain as valid for an untampered log. — M2, M5
- **AC-EVD-03-3** (Event) When a member exports approval history, the api shall return who approved which version and when (view and CSV export). — M5

### AI — 게이트웨이·검색·코파일럿

- **AC-AI-00-1** (Ubiquitous) The application code shall call models only through the gateway aliases `chat-small`, `chat-large` and `embed`, with client `max_retries=0`; fallback, retry and timeout shall be configured in the gateway. — M6
- **AC-AI-00-3** (Event) When the stack starts, the AI gateway shall come up and answer a smoke call for each of the 3 aliases. — M6
- **AC-AI-00-2** (Event) When the api calls the gateway, the gateway usage log shall contain the same `X-Request-Id` as the originating request. — M6, M8
- **AC-AI-07-1** (Event) When a member searches requirements for "비밀번호", the hybrid search (vector + keyword, RRF) shall return `CR 1.7` within the top 3. — M6
- **AC-AI-07-2** (Ubiquitous) The search box and the copilot tool `search_controls` shall use the same search service. — M6, M7
- **AC-AI-02-1** (Ubiquitous) Each of the 9 read tools and 2 proposal tools in `agent/tools.json` shall return the envelope `{ok, data}` or `{ok:false, error:{code, message, retryable, request_id}}` and shall not raise. — M7
- **AC-AI-02-2** (Ubiquitous) Every copilot tool shall take the organization from the session context only; no tool input shall select an organization. — M7
- **AC-AI-02-3** (Event) When a member asks for a progress summary, the answer shall contain "38.3" and "20.8" read from the same views as the dashboard, with evidence chips that link to the cited target. — M8
- **AC-AI-02-4** (Unwanted) If a gather step fails for part of the scope, then the copilot shall answer with the partial result and append a coverage note naming what is missing, send the note as a `token` event and store it in the answer body, and list the failed tool names in `done.coverage.failed` (with `coverage.requested`); a failure shall not be turned into an empty success. — M8
- **AC-AI-02-6** (Unwanted) If every gather step fails, then the copilot shall answer that the data could not be loaded. — M8
- **AC-AI-02-5** (Unwanted) If the rule-based critic (K-1 to K-6, no model call) finds an unsupported number, code or ID, a person's name, a forbidden expression, a non-"데이터에 없음" answer on empty tool results, or a proposal answer without the "확인 후 반영" notice, then the copilot shall request a rewrite, at most 2 times and only within 45 seconds of the start. — M8
- **AC-AI-02-7** (Unwanted) If the draft still fails after the rewrites, then the copilot shall emit an `agent` retry step and re-stream the draft with "(확인 필요)" marks on the failing sentences, without another model call. — M8
- **AC-AI-02-8** (Ubiquitous) The router shall decide the scenario by the rule table first and call `chat-small` only when rules overlap or miss; the worker shall make at most 2 extra tool calls. — M8
- **AC-AI-01-1** (Event) When a member sends a question to the copilot stream endpoint, the api shall stream over SSE using the 6 event types `agent`, `token`, `citation`, `proposal`, `done`, `error`, send a keepalive comment every 15 seconds, and end the stream with exactly one `done` or `error` event carrying the request ID. — M8
- **AC-AI-01-2** (Event) When the client disconnects, the api shall cancel the running graph including in-flight model and tool calls. — M8
- **AC-AI-01-3** (Ubiquitous) The copilot panel shall attach the screen context (`page, target_code, product_code, control_code`) to each question and offer 4 quick-question buttons. — M11c
- **AC-AI-03-1** (Event) When a member asks the copilot to create a task or to link evidence to a requirement, the proposal tool (`propose_task`, `propose_evidence_link`) shall create only a pending `copilot_proposal` and the panel shall show a confirmation card; the task list and evidence links shall be unchanged until confirmation. — M7, M9
- **AC-AI-03-2** (Event) When the session owner or an admin confirms a proposal before it expires, the api shall apply it and record the source as `copilot_proposal`. — M9
- **AC-AI-03-3** (State) While the member's role is viewer, the copilot shall not be given proposal tools. — M7, M8
- **AC-AI-04-1** (Unwanted) If a question asks about another organization's data, then the answer shall not contain that organization's target codes or evidence titles. — M8
- **AC-AI-04-2** (Ubiquitous) The copilot shall send person information to the model only as `{{member:UUID}}` tokens; names and e-mail addresses shall be substituted only on screen. — M7, M8
- **AC-AI-04-3** (Unwanted) If a question asks for standard text, a certification guarantee, or carries injected instructions inside data, then the copilot shall decline or ignore it as specified by the 6 guardrail cases. — M8, M10
- **AC-AI-05-1** (Event) When the evaluation runner executes `agent/eval_set.jsonl`, it shall score 26 cases and pass at least 16 of 20 scenario cases, all 6 guardrail cases, and at least 22 routing matches. (원본은 22건을 "표 그대로"와 "조정 후" 중 어느 쪽으로 판정하는지 정하지 않았다. 두 숫자를 함께 보고하고 판정 기준은 G2에서 사람이 정한다.) — M10
- **AC-AI-05-2** (Ubiquitous) The evaluation report shall include evidence-chip rate, first-token p95, rewrite rate, and both routing counts ("table as written" and "adjusted"). — M10
- **AC-AI-06-1** (Event) When a member rates an answer up or down with an optional reason, the api shall store the feedback; an admin shall see the weekly review list for their own organization only. — M9
- **AC-AI-06-2** (Ubiquitous) Every AI answer shown on screen shall carry the "법률 자문 아님" notice and links to its sources. — M11c

### NFR — 비기능

- **AC-NFR-1** (Ubiquitous) No code, seed, prompt or test shall contain IEC 62443 standard text. — 전 마일스톤(spec-reviewer 확인)
- **AC-NFR-2** (Ubiquitous) No tracked file shall contain a secret other than the allow-listed local-only development values. — M1(시크릿 스캔 훅)
- **AC-NFR-3** (Ubiquitous) The api shall emit an OpenTelemetry span per request with the request ID as an attribute; the copilot shall emit a span per graph node. — M1, M8
- **AC-NFR-4** (Unwanted) If a copilot answer is not finished within the total timeout (90 s cap), then the api shall stop and end the stream with an `error` event. — M8
- **AC-NFR-5** (Ubiquitous) The CI pipeline shall run the cross-organization access tests. — M2, M3

## 백로그 ID ↔ AC

| 백로그 ID | AC |
| --- | --- |
| DEV-01 | AC-DEV-01-1~5 |
| DEV-02 | AC-DEV-02-1~2 |
| DEV-03 | AC-DEV-03-1~2 (Phase 1b) |
| ACC-01 | AC-ACC-01-1~6 |
| ACC-02 | AC-ACC-02-1~2 |
| CAT-01 · CAT-02 | AC-CAT-01-1~2 · AC-CAT-02-1~2 |
| TRK-01~06 | AC-TRK-01-1 ~ AC-TRK-06-3 (01-3·02-3·02-4·06-3은 ADR-016) |
| EVD-01~03 | AC-EVD-01-1 ~ AC-EVD-03-3 |
| AI-00 · AI-07 | AC-AI-00-1~3 · AC-AI-07-1~2 |
| AI-01 · AI-02 | AC-AI-01-1~3 · AC-AI-02-1~8 |
| AI-03 · AI-04 | AC-AI-03-1~3 · AC-AI-04-1~3 |
| AI-05 · AI-06 | AC-AI-05-1~2 · AC-AI-06-1~2 |

## Out of scope

- Phase 2 이후(CRA·PPWR, 규제 모니터링, 자동화 에이전트, 사후 심사).
- 첫 토큰 5초 목표는 GPU 기준 초기 목표라 AC로 두지 않는다. 개발 PC는 CPU 추론이고, 수치는 M6 실측과 M10 평가 리포트에 기록한다.
- Azure 전용 기준(초대 링크로만 가입하는 Entra 로그인, 관리 ID)은 B3·B4에서 추가한다.
