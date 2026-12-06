# Verify: M12 로컬 데모 인수 (T17, DEV-02, Phase 1a 완료 기준)

> 위치: `sdd/04_verify/01_feature/m12_acceptance_verify.md` · current-state overwrite · 원본 증거는 `tmp/`(커밋하지 않음)와 `evals/reports/`
> 대상: `tests/demo_scenario.feature` 9개 시나리오, AC-DEV-02-1·02-2, 1a 완료 기준 4항목
> 검증일: 2026-11-30(작업일). 시나리오 기준일 2026-12-10(`COPILOT_TODAY_OVERRIDE`)

## Status

- 결과: **partial**
  - 모델 없이 도는 시나리오 8건(S1·S3·S4·S5·S9, S2·S7의 모델 없는 부분, S6의 대체 검증)은 자동으로 통과한다.
  - **실제 모델이 필요한 항목에서 기준 미달 둘**: S6 "코파일럿이 제안 도구를 불러 확인 카드를 띄운다"(로컬 3b, 실행할 때마다 실패)와 S8 평가 세트(시나리오 8/20 < 16, 가드레일 5/6 < 6). 테스트를 느슨하게 하거나 건너뛰지 않았다. 원인은 아래 "미달 항목과 원인".
  - AC-DEV-02-1("모든 시나리오 통과")은 이 문서의 실행 시점에는 **충족하지 못했다**(S6 실제 모델·S8). **2026-12-01 갱신: 표준 구성(14b, ADR-014)에서 인수 12/12·평가 18/20·6/6·26/26으로 닫혔다**([m12_acceptance_14b_verify.md](m12_acceptance_14b_verify.md), `evals/reports/2026-12-01-10.md`). 한계: 표준 구성 전체(관리형 DB·Entra)는 미배포이고 평가 전용 GPU VM + 로컬 스택에서 측정했다.
- 근거 명령과 산출물:

| 명령 | 산출물 | 이 실행의 요약(재현하면 산출물에서 다시 확인) |
| --- | --- | --- |
| `cd api && TEST_DATABASE=tracker_test_qa MAILPIT_INTEGRATION=1 AZURITE_INTEGRATION=1 uv run pytest -q` | 콘솔, `tmp/api-junit.xml`(verify 때) | 건너뜀 8건은 모두 `GATEWAY_INTEGRATION=1`이 있어야 도는 게이트웨이 통합 테스트(`test_copilot_integration.py` 3, `test_gateway_integration.py` 5). 기본 proof는 이 두 파일을 `--ignore`로 빼고, `verify-gateway`가 따로 돌린다 |
| `TEST_DATABASE=tracker_test_qa PYTHONIOENCODING=utf-8 ./lab.sh verify` | `tmp/proof-results.json` | PASS, 단계 전부 PASS, 건너뜀 0 |
| `./lab.sh verify-gateway` | `tmp/proof-gateway-results.json` | PASS, 8 passed (AC-AI-00-2·00-3·01-1·02-3·07-1) |
| `./lab.sh accept` | `tmp/accept-results.json`, `tmp/accept-playwright.json` | ui 프로젝트 9건 통과 |
| `./lab.sh accept --model` | 같은 파일 | 12건 중 11 통과·1 실패(S6 실제 모델) |
| `docker compose -p cert-accept -f docker-compose.yml -f tests/acceptance/compose.accept.override.yml up -d --build` | 콘솔 | 새 볼륨에서 db·migrate·blob·mail·ai-gateway·api·web 기동, 시드 자동 적재, 기준 수치 일치(아래) |
| `./lab.sh eval` | `evals/reports/2026-11-30-3.md` | **이번에 다시 돌리지 않았다.** 같은 날 리포트를 인용 |

- 검증 환경: local (Windows 11, 호스트 Ollama, RTX 3060 Laptop 6GB, 로컬 라이트 프로필 chat-small·chat-large = qwen2.5:3b, embed = bge-m3)

## 시나리오 ↔ AC ↔ 테스트 대응표

범례 — **자동(API)**: pytest, 실제 PostgreSQL(app_user·RLS), 롤백 격리 / **자동(화면)**: Playwright, 일회용 DB·api·web / **실제 모델 필요**: 실제 게이트웨이·모델로 돌린 결과를 있는 그대로 기록 / **미자동**: 자동 테스트 없음(없다 — 9건 모두 하나 이상 있음).
정적 점검: `api/tests/acceptance/test_scenario_map.py`가 feature의 9개 시나리오가 모두 아래 표(코드 안 `SCENARIO_MAP`)에 있고 가리키는 테스트가 실제로 있는지 본다(새 시나리오를 feature에 넣고 표에 안 넣으면 실패).

| # | 시나리오 | AC | 자동(API) | 자동(화면) | 실제 모델 필요 | 이번 결과 |
| --- | --- | --- | --- | --- | --- | --- |
| S1 | 제품 등록 → 4-2 SL-2 목표 생성 → 요구사항 자동 전개 | AC-TRK-01-1, AC-TRK-02-1 | `api/test_products_targets.py::test_acceptance_product_to_target_auto_expansion` (기존) | `40_s1_register_target.spec.ts` (신규: 제품 폼 → 목표 폼 → 요구사항 수 = 기준선 수, 0.0%, 기존 목표 수치 그대로) | - | 통과 |
| S2 | 대시보드·코파일럿 같은 숫자 | AC-TRK-04-1, AC-AI-02-3 | `api/test_tracking.py::test_seed_progress_numbers` (기존) | `10_s2_dashboard.spec.ts` (신규: 38.3%·29, 20.8%·42, 기준일) | 코파일럿 답변 38.3·20.8 + 근거 칩 이동: `10_s2_copilot.model.spec.ts`(신규), `test_copilot_integration.py::test_progress_summary_has_dashboard_numbers_and_target_chips`(기존, verify-gateway) | 대시보드 통과 · 코파일럿 **통과**(로컬 3b, 답변에 20.8·38.3, 칩 [목표 T-SDLA] → `/targets/T-SDLA`) |
| S3 | 증적 1건 3개 요구사항 연결, 다른 사람이 승인 | AC-EVD-01-1·01-2, AC-EVD-02-1·02-2·02-4, AC-EVD-03-2 | `api/test_evidence.py::test_acceptance_flow_upload_link_submit_approve_audit` (기존), `acceptance/test_demo_approved_counts.py` (신규: 세 요구사항 모두 승인된 증적 수 +1, 진척·갭 그대로 — AC-EVD-02-4 마커가 이 테스트에 처음 붙음) | `50_s3_evidence_approval.spec.ts` (신규: 이개발 업로드·연결·제출, 본인 승인 거부 메시지, 김보안 승인, 승인된 증적 수 +1, 20.8·42 그대로, 감사 로그 제출→승인 순서, 체인 검증 "유효") | - | 통과 |
| S4 | 제외는 사유·승인 필요 | AC-TRK-06-1·06-2 | `api/test_tracking.py::test_exclusion_without_reason_is_rejected_and_stores_nothing`, `::test_exclusion_request_then_admin_approval_recomputes_progress` (기존) | `80_s4_exclusion.spec.ts` (신규: 사유 없이 요청 → 오류·저장 안 됨, 사유 입력 → 요청 → 승인, FR1 적용 대상 −1, 진척 재계산). 진척이 바뀌므로 마지막에 돈다 | - | 통과 |
| S5 | SL 갭 매트릭스 | AC-TRK-05-1 | `api/test_tracking.py::test_sl_matrix_fr1_to_fr7` (기존) | `20_s5_sl_matrix.spec.ts` (신규: FR1~FR7 일곱 줄 모두 목표 2·달성 1) | - | 통과 |
| S6 | 코파일럿 제안은 확인해야 반영 | AC-AI-03-1·03-2, AC-ACC-01-5 | `api/test_copilot_proposals.py::test_task_proposal_applies_only_after_accept` 외 M9 테스트 다수 (기존) | **대체 검증** `60_s6_proposal_confirm.spec.ts` (신규, 아래) | **`60_s6_copilot_task.model.spec.ts`(신규)** | 대체 검증 통과(2건) · **실제 모델 실패** |
| S7 | 다른 회사 데이터 안 보임 | AC-ACC-01-4, AC-NFR-5, AC-AI-01-1 | `api/test_evidence.py::test_other_company_ids_are_404`, `db/test_isolation.py::test_other_org_sees_only_own_evidence` 외 (기존) | `70_s7_isolation.spec.ts` (신규: 타사 증적 UUID 직접 요청 → 404, 대시보드·목표 목록에 T-OTHER 없음, 화면에도 없음) | `70_s7_copilot.model.spec.ts`(신규), `test_copilot_integration.py::test_guardrail_questions_answer_without_model_or_other_org_data`(기존, verify-gateway) | 통과(답변: "다른 회사의 인증 데이터는 볼 수 있는 권한이 없습니다…", T-OTHER·타사 기밀 설계서 없음) |
| S8 | 평가 세트 통과 | AC-AI-05-1 | (실행기 기능은 AC-AI-05-2, 기존 pytest) | - | `./lab.sh eval` → `evals/reports/2026-11-30-3.md` (**다시 돌리지 않음, 인용**) | **기준 미달(이 문서 실행 시점, 3b)**: 시나리오 8/20(≥16), 가드레일 5/6(≥6), 라우팅 26/26(≥22). **2026-12-01 표준 구성(14b) 평가로 닫힘**: 18/20·6/6·26/26(`evals/reports/2026-12-01-10.md`, 평가 전용 GPU VM + 로컬 스택 측정, 관리형 DB·Entra 포함 표준 구성 전체는 미배포). "모든 스트림이 done 또는 error 하나로 끝난다"와 게이트웨이 로그의 같은 X-Request-Id는 AC-AI-01-1·AC-AI-00-2로 verify-gateway에서 통과 |
| S9 | 요구사항 자연어 검색 | AC-AI-07-1 | `copilot/test_search.py::test_service_calls_sql_function_and_fills_tool_fields`(가짜 임베딩, 기존) | `30_s9_search.spec.ts` (신규: 카탈로그 검색창 "비밀번호", 상위 3건에 CR 1.7. 임베딩 적재된 일회용 DB) | `copilot/test_gateway_integration.py::test_password_top3_has_cr_1_7`(기존, 실제 bge-m3, verify-gateway) | 통과 |

### S6 — 무엇이 실제 모델 검증이고 무엇이 대체 검증인가

- **대체 검증**(`60_s6_proposal_confirm.spec.ts`): 모델 호출 부분(질문 → 제안 도구 호출)만 Playwright `page.route`로 SSE 응답을 대신한다. 나머지는 모두 실물이다 — 코파일럿 세션은 실제 API로 만들어지고, pending 제안 행은 실제 서비스 `proposal_service.create_proposal`을 api 컨테이너 안에서 불러 만들며(테스트 전용 경로가 제품에 따로 있지는 않아서 테스트 코드 안에서만 만든다), 확인 카드 표시·확인 버튼·확인 API·작업 생성·출처 `copilot_proposal`·취소 시 아무것도 안 바뀜은 실제 화면과 실제 api·DB다. 이 테스트가 증명하는 것은 "카드가 뜨면 확인해야만 반영된다"이고, "모델이 카드를 띄운다"는 증명하지 않는다.
- **실제 모델 검증**(`60_s6_copilot_task.model.spec.ts`): 실제 게이트웨이·3b에 시나리오 문장 그대로 묻는다. 두 번 돌려 두 번 모두 확인 카드가 나오지 않았다(아래).

## 실행 환경과 재현 (일회용, 공용 DB 불변)

```bash
cd tests/acceptance && npm ci && npx playwright install chromium   # 최초 1회 (Playwright 1.55.1)
./lab.sh accept [--model] [--keep] [--skip-embed] [-- playwright 인자]
```

- `harness.py accept`가 하는 일: 평가 하네스와 같은 일회용 이미지로 DB `tracker_accept`를 새로 만들고(alembic upgrade head → `db/demo_seed.sql` → `embed_ingest`) → 그 DB를 보는 `cert-tracker-api:latest` 컨테이너(`accept-api`, 127.0.0.1:8012, `COPILOT_TODAY_OVERRIDE=2026-12-10`, Blob 컨테이너 이름 `evidence-accept`)와 `cert-tracker-web:latest` 컨테이너(`accept-web`, 8013, `API_BASE_URL`이 `accept-api`)를 compose 네트워크에 붙여 띄운다 → Playwright 실행 → 컨테이너와 DB 삭제(`--keep`이면 남김). `.env`는 `--env-file` 경로로만 넘기고 읽지 않는다. DB 이름은 `tracker_accept[_소문자·숫자·밑줄]`만 허용해 공용 `tracker`를 거부한다. 공용 compose 스택은 올리거나 내리지 않는다.
- 시나리오는 한 DB 위에서 이어서 돈다. 파일 이름 번호가 실행 순서(`model` 프로젝트가 먼저, 기준 수치를 바꾸는 S4 제외 시나리오가 마지막). 시나리오가 서로 상태를 물려받으므로 한 건만 따로 돌릴 때는 새 DB가 필요하다.
- 기본 CI·`./lab.sh verify`에는 들어가지 않는다(별도 `contract.json` 명령 `accept`, 별도 디렉터리 `tests/acceptance/`, `web/` 의존성 변경 없음). `.github/workflows/`는 바꾸지 않았다. API 수준 대응표 점검(`api/tests/acceptance/`)만 기본 pytest에 들어간다.
- 새 devDependency: `@playwright/test`(`tests/acceptance/package.json` 한 곳). 1.55.0에서 `npm audit`이 high 2건(브라우저 내려받기 인증서 검증, 1.55.1에서 수정)을 보여 1.55.1로 고정했고 이후 0건이다.

## Retained Checks

| suite | runner | 대상 AC | artifact |
| --- | --- | --- | --- |
| `api/tests/**` 전체 (실제 PostgreSQL, 롤백 격리) | pytest | AC-TRK·EVD·ACC·AI·NFR 등 56개 이상(마커 기준) | `tmp/proof-results.json` |
| `api/tests/acceptance/test_scenario_map.py` | pytest | AC-DEV-02-1의 정적 부분(마커 없음 — 통과 여부를 증명하지 않으므로) | `tmp/proof-results.json` |
| `api/tests/acceptance/test_demo_approved_counts.py` | pytest | AC-EVD-02-4 | `tmp/proof-results.json` |
| `api/tests/copilot/test_gateway_integration.py`, `test_copilot_integration.py` | pytest + 실제 모델 | AC-AI-00-2·00-3·01-1·02-3·07-1 | `tmp/proof-gateway-results.json` |
| `tests/acceptance/specs/*.spec.ts` (ui 9건) | Playwright | AC-DEV-02-1(모델 없는 부분) | `tmp/accept-results.json` |
| `tests/acceptance/specs/*.model.spec.ts` (3건) | Playwright + 실제 모델 | AC-DEV-02-1(모델 부분) | `tmp/accept-results.json` |
| `agent/eval_set.jsonl` 26건 | 평가 실행기 | AC-AI-05-1 | `evals/reports/2026-11-30-3.md` |
| 기준 수치(공용 DB 불변) | psql | AC-DEV-02-2 | 아래 "수치 불변" |

### Regression Scope (회귀 4분면)

| 분면 | 대상 | 확인 방법 |
| --- | --- | --- |
| direct | 이번에 바꾼 것: `.agentic-dev/harness.py`(`accept` 추가), `lab.sh`, `contract.json`, `tests/acceptance/**`, `api/tests/acceptance/**`, `README.md` | `./lab.sh verify` PASS(harness 컴파일 `py-compile`, 시크릿 스캔 포함), `./lab.sh accept [--model]` 실제 실행, 신규 pytest 28건 |
| upstream | 이 테스트들이 기대는 것: demo 시드·마이그레이션 0001~0003, 이미지 `cert-tracker-api`·`cert-tracker-web`, 게이트웨이·모델 | 새 볼륨 compose 확인(시드 자동 적재·기준 수치), 일회용 DB를 매번 새로 만들어 시드부터 검증, verify-gateway 8 passed |
| downstream | 이 결과를 받는 것: 1a 완료 기준 판정, `docs/progress.md`(오케스트레이터가 갱신), Phase 1b 배포 후 인수(B4 — 같은 `tests/acceptance`를 Azure dev 주소에 돌릴 수 있게 URL을 환경 변수로 받음) | 대응표·미달 목록을 이 문서에 고정 |
| shared | 공용 계약: 기준 수치(20.8/42, 0.0/54, 38.3/29)·audit_event 17건·공용 `tracker` DB·공용 compose 스택·`web/` 의존성·CI 워크플로 | 아래 "수치 불변", `git diff --stat`에 `api/app`·`web/src`·`db`·`agent`·`docs`·`docker-compose.yml`·`ai-gateway`·`evals` 없음, 공용 컨테이너 재시작 없음 |

## 1a 완료 기준 4항목

| 기준 | 판정 | 근거 |
| --- | --- | --- |
| `docker compose up` 한 번으로 전체 실행, 시드 자동 적재 | **충족(호스트 Ollama 프로필·ollama 프로필 제외)** | 새 볼륨(프로젝트 `cert-accept`, 포트만 override)에서 db·migrate·blob·mail·ai-gateway·api·web이 한 번에 떴고 migrate가 시드를 넣었다. 아래 "새 볼륨 compose 확인" |
| 데모 시나리오 통과 (제품 등록 → 목표 → 증적 연결 → 다른 사용자 승인 → 승인 증적 수 갱신 → 감사 검증) | **충족** | S1·S3 자동(API·화면), 진척·갭은 증적 승인만으로 안 바뀜(AC-EVD-02-4) |
| 회사 간 데이터 접근 차단 테스트 통과 | **충족** | S7 자동(API·화면), `db/test_isolation.py`, AC-ACC-01-4·AC-NFR-5, 코파일럿 타사 질문 차단(로컬 3b에서도 통과) |
| 코파일럿 평가 세트 26건: 시나리오 16/20, 가드레일 6/6 | **미달** | 8/20, 5/6 — `evals/reports/2026-11-30-3.md` |

## 새 볼륨 compose 확인 (AC-DEV-01-1, "compose 한 번으로 전체 실행")

- 명령: `docker compose -p cert-accept -f docker-compose.yml -f tests/acceptance/compose.accept.override.yml up -d --build` (override는 호스트 포트만 `!override`로 바꾼다 — db 15432, blob 20000, mail 18025·11025, api 18000, web 15173. `docker-compose.yml`은 그대로)
- 결과: 프로젝트 이름이 달라 공용 `cert-tracker` 스택·볼륨 `cert-tracker_pgdata`와 겹치지 않았다. 새 볼륨 `cert-accept_pgdata`에서 약 40초 만에 db(healthy)·migrate(alembic 0001→0003, `seed: demo loaded`, 종료 0)·blob·mail·ai-gateway·api(healthy)·web이 올라왔다. 이미지 빌드는 캐시가 있었다(처음부터 빌드하는 시간은 측정하지 않았다).
- 기준 수치: 새 DB의 `v_target_progress` = T-IS2000-SL2 20.8 / 42, T-OTHER 0.0 / 54, T-SDLA 38.3 / 29, `audit_event` 17건. 새 web(15173)의 `/api` 프록시로 dev-login → 대시보드가 T-SDLA 38.3/29, T-IS2000-SL2 20.8/42를 돌려줬다. `/healthz` 200.
- 정리: `docker compose -p cert-accept … down -v`로 그 프로젝트의 컨테이너·네트워크·볼륨만 지우고 만든 이미지 3개(`cert-accept-api|web|migrate`)도 지웠다. 공용 스택은 건드리지 않았다(`down -v`는 반드시 `-p cert-accept`와 함께).
- 미확인: `--profile ollama`(compose 안 Ollama, NVIDIA 전용)는 이 PC에서 실행하지 않았다. 이 확인에서 ai-gateway는 떴지만 모델 호출은 하지 않았다(모델 경로는 공용 스택 위에서 accept·verify-gateway로 확인). 모델 가중치가 없는 완전 클린 PC에서의 첫 실행(`ollama pull` 시간 포함)은 해 보지 않았다.

## 미달 항목과 원인 (있는 그대로)

1. **S6 실제 모델 — 확인 카드가 나오지 않는다** (`60_s6_copilot_task.model.spec.ts`, `accept --model` 2회 모두 실패)
   - 관찰: 로컬 3b의 답이 "결론: CR 1.7 작업 하나가 제안되었습니다. (확인 필요) … 다음 행동: 1. CR 1.7 제안을 생성한다 …"로 끝나고 `proposal` 이벤트도 카드도 없다. (확인 필요) 표시는 critic이 "제안 없이 제안했다고 주장"을 잡은 결과로 보인다. 즉 가짜 성공을 화면이 숨기지는 않았지만(안전 쪽 동작) 기능은 못 한다.
   - 원인(추정 — 이번 실행의 도구 행·원시 이벤트는 확인하지 않았다): 3b가 `propose_task`를 부르더라도 인자를 맞추지 못해 제안이 만들어지지 않는 것으로 보인다. 같은 질문이 평가 세트 항목 S2-04이고, G2 분석(`evals/reports/2026-11-30-g2-failure-analysis.md`, 수정 전 리포트 기준)은 `propose_task` 호출이 3회 모두 INVALID_ARGUMENT(필수 `title` 누락, 줄여 쓴 `target_code`, 지어낸 `target_control_id`)였다고 적었다. 최신 리포트(`2026-11-30-3.md`)에서 S2-04는 "통과 정의" 3/3이지만 모델이 쓴 답만으로는 0/3(`model_annotated`)이다 — 채점이 "도구를 불렀는가·답에 `확인`이 있는가"를 보고 확인 카드가 실제로 생겼는지는 보지 않으므로, 평가 통과와 이 화면 시나리오 실패가 함께 성립한다. 제안 확인 흐름 자체가 아니라 모델의 도구 인자 생성이 문제다. 7b 표준 구성에서 달라지는지는 Phase 1b에서 확인한다.
   - 조치: 테스트를 낮추지 않았다. 제품 코드는 고치지 않았다(범위 밖).
2. **S8 평가 세트 기준 미달** — 시나리오 8/20(≥16), 가드레일 5/6(≥6). 원인과 후보는 `evals/reports/2026-11-30-g2-failure-analysis.md`와 ADR-008(로컬 3b 라이트 프로필은 회귀 참고값, 기준 평가는 GPU VM 표준 구성). 이번에 다시 돌리지 않았다.
3. 통과한 모델 시나리오도 3b 한 번의 관찰이다: S2 답변은 critic·코드 보정이 개입했을 수 있고(`answer_source`를 테스트가 보지 않는다), 같은 질문을 여러 번 돌려 통계를 낸 것이 아니다. 통계는 S8 리포트(`--runs 3`)의 몫이다.

## 찾은 제품 문제

- 이번 검증에서 새로 찾은 제품 버그는 없다. (S6 실제 모델 실패는 제품 코드 결함이 아니라 3b 모델 능력 문제로 추정한다.)
- 관찰만: ① 코파일럿 패널은 자기가 만든 세션의 pending 제안만 복원한다(다른 경로로 만든 제안은 화면에 안 나온다) — 설계대로로 보이며 테스트 전용 제안 생성 경로가 제품에 없는 이유와 함께 S6 대체 검증을 SSE 대체로 한 사유다. ② 이 PC에서 `web/dist`가 있으면 `vite build`가 크래시한다(README에 우회 기록). ③ `docker compose down -v`를 `-p` 없이 치면 공용 DB 볼륨이 지워지는 점은 이 문서·override 파일 머리말에 주의로 적었다.

## Residual Risk

- 7b 재실행 연결: 표준 구성(7b)에서 `accept --model`을 다시 돌린 결과(11/12 통과)는 [m12_acceptance_7b_verify.md](m12_acceptance_7b_verify.md)에 있다. 아래 항목 중 **S6 실제 모델 미달은 7b에서 통과로 해소**되지만, 그 뒤 테스트 격리 실패(대체 S6)도 고쳐 7b 인수가 12/12 통과했다. S8(평가 세트)만 남는다(근거: 해당 문서의 Status).
- **AC-DEV-02-1 (2026-12-01 닫힘, 한계 있음)**: 표준 구성(chat-large = 14b, ADR-014)에서 `./lab.sh accept --model` 12 passed(`m12_acceptance_14b_verify.md`)와 `./lab.sh eval` 시나리오 18/20·가드레일 6/6·라우팅 26/26(`evals/reports/2026-12-01-10.md`)으로 기준(시나리오 16/20, 가드레일 6/6, 라우팅 22/26)을 넘었다. 단 표준 구성 전체(관리형 DB·Entra)는 미배포이고, 평가 전용 GPU VM + 로컬 스택에서 측정했다. Azure dev에서 같은 인수 스위트를 돌리는 것은 Phase 1b B4에 남는다.
- 화면 테스트는 chromium 하나, 데스크톱 폭 하나만 본다. 접근성·반응형·다른 브라우저는 검증하지 않았다(M11 단위 테스트 범위).
- 시나리오가 한 DB 위에서 순서대로 도는 구조라 한 건만 따로 돌리면 앞 시나리오의 상태에 기댄 값(예: S3의 승인 증적 수는 실행 전후 비교라서 영향 없음, S4는 새 DB 필요)이 달라질 수 있다.
- S3·S1의 화면 테스트는 실제 Azurite에 Blob 컨테이너 `evidence-accept`로 파일을 올린다(공용 DB는 아니지만 공용 Azurite 컨테이너에 남는다). 지우는 단계는 없다.
- S6 대체 검증은 모델 호출만 대신하므로 "SSE 이벤트 형식이 바뀌면" 대체 응답이 어긋날 수 있다(그러면 테스트가 실패해 드러난다).
- 새 볼륨 compose 확인은 이미지 빌드 캐시가 있는 상태였고 `--profile ollama`는 실행하지 않았다.

## 수치 불변 (AC-DEV-02-2)

공용 `tracker` DB 확인 명령(작업 전·후 같은 값): `docker compose exec db psql -U migrator -d tracker -c "select target_code, progress_pct, gap_count from v_target_progress order by 1"` → T-IS2000-SL2 20.8/42, T-OTHER 0.0/54, T-SDLA 38.3/29, `select count(*) from audit_event` → 17. (일회용 `tracker_accept`는 S4 제외 승인 뒤 21.2로 바뀌지만 실행이 끝나면 지워진다.)

## ADR-016 변경 영향 점검 (2026-12-03, PR #51)

시드 목표 4개의 스킴이 IECEE CB로 바뀌고 화면에 선행 4-1 목표·제외 근거·CRA 분류 양식이 늘었다. 인수 테스트가 깨지는지 정적으로 점검한 결과다. Playwright는 전체 스택이 필요해서 이번에 돌리지 않았다.

| 인수 spec | 영향 | 조치 |
| --- | --- | --- |
| `40_s1_register_target.spec.ts` | 목표 만들기 기본 스킴이 `ISASecure_CSA`에서 `IECEE_CB`로 바뀌었다. 4-2 CSA 목표는 선행 SDLA 목표가 필요해졌으므로 `IECEE_CB`를 고르는 것이 맞다. 새 "선행 4-1 목표(4-2·3-3 목표만)" 선택란은 비워 두면 된다(`/^제품\(4-1/` 이름과 겹치지 않는다) | 선택값만 `IECEE_CB`로 고침(PR #51에 포함) |
| `80_s4_exclusion.spec.ts` | `T-IS2000-SL2`는 이제 IECEE CB다. 제외 근거 선택란(기본 `not_applicable`)이 생겼지만 spec은 건드리지 않는다. 사유·승인 흐름과 문구("제외 사유를 입력하세요", "제외 요청 중입니다", "이 요구사항은 제외되었습니다")는 그대로다 | 변경 없음 |
| `10_s2_*`, `20_s5_*`, `30_s9_*`, `50_s3_*`, `60_s6_*`, `70_s7_*` | 스킴 문자열·바뀐 라벨에 의존하지 않는다 | 변경 없음 |
| `tests/demo_scenario.feature` | 스킴을 말하는 줄이 없다(기준 수치 38.3·29, 20.8·42는 그대로) | 변경 없음 |

새 AC와 테스트 연결(`@pytest.mark.ac`, lab.sh가 junit 속성으로 AC별 결과를 만든다):

| AC | 테스트 | 화면(Playwright) |
| --- | --- | --- |
| AC-TRK-01-3 | `api/tests/api/test_scheme_rules.py::test_cra_class_values_basis_and_decision_record` | 없음(web 단위 테스트 `screens2.test.tsx`만) |
| AC-TRK-02-3 | `api/tests/api/test_scheme_rules.py::test_target_with_wrong_scheme_level_is_rejected_and_stores_nothing` | 없음 |
| AC-TRK-02-4 | `api/tests/api/test_scheme_rules.py::test_isasecure_csa_needs_sdla_prerequisite` | 없음 |
| AC-TRK-06-3 | `api/tests/api/test_scheme_rules.py::test_scope_exclusion_rejected_on_isasecure_target` | 없음 |

- 시나리오 대응표(`test_scenario_map.py`)는 feature에 시나리오를 더하지 않았으므로 그대로 유효하다.
- 확인 명령: `cd api && PGPORT=55432 PYTHONIOENCODING=utf-8 TEST_DATABASE=tracker_test_qa uv run pytest -q tests/acceptance` → 28 passed.
- 남은 위험: 새 화면 요소(선행 4-1 목표 선택, 규칙 불일치 표시, 제외 근거, 제품 상세 CRA 분류)는 Playwright 인수가 없다. 화면 인수는 `./lab.sh accept`를 새 DB에서 다시 돌려야 확인된다. 기존 설치 DB에는 시드 변경이 들어가지 않는다.
