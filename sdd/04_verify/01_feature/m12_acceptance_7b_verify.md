# Verify: M12 로컬 인수 — 표준 구성(7b) 재실행 (T17, DEV-02)

> 위치: `sdd/04_verify/01_feature/m12_acceptance_7b_verify.md` · current-state overwrite · 원본 증거는 `tmp/`(커밋하지 않음)와 `portfolio/captures/`
> 대상: `tests/demo_scenario.feature` 9개 시나리오 중 실제 모델이 필요한 부분(S2·S6·S7)과 화면 시나리오 전체. 3b 라이트 프로필 결과는 [m12_acceptance_verify.md](m12_acceptance_verify.md)
> 검증일: 2026-11-30(작업일). 시나리오 기준일 2026-12-10(`COPILOT_TODAY_OVERRIDE`)

## Status

- 결과: **최종 12/12 통과** (재실행, `tmp/accept-results.7b-run2.json`의 `counts` = expected 12). 첫 실행은 11/12(실패 1건)였고, 원인은 테스트 격리였으며 테스트를 고쳐 닫았다.
  - 첫 실행(`7b-run1`): 11 통과 · 1 실패. 실패는 `60_s6_proposal_confirm.spec.ts`의 대체 S6 "기존 같은 제목 작업 0건" 가정(17줄). 앞서 도는 모델 S6이 7b에서 성공해 같은 제목의 작업(출처 `copilot_proposal`)을 남겼기 때문이다. 제품 결함이 아니다.
  - 수정: 그 가정을 **전후 비교**로 바꿨다. 시작 시점의 같은 제목 작업 id를 기억해 두고, (a) 확인 전에는 id 집합이 그대로이고 제안 상태가 pending, (b) 확인 뒤 같은 제목 작업이 정확히 1건 늘고, (c) 그 중 시작 때 없던 작업이 정확히 1건이며 출처가 `copilot_proposal`임을 본다. 확인 전에 반영되지 않음·확인 시 한 번만 반영됨(규칙 4)은 그대로 검증하고, 이미 같은 제목이 있어도 "이번 확인으로 생긴 작업"을 가려낸다. 모델 S6 테스트 단언, 시드, 기준 수치는 바꾸지 않았다.
  - 재실행(`7b-run2`, `--keep` 없이 — 일반 정리 경로 확인): 12 passed, 대체 S6 통과(3.5s), 모델 S6 통과(11.5s). 정리 줄 `accept: removed containers and database tracker_accept`.
  - 모델 없는 `./lab.sh accept`(ui 프로젝트만, 게이트웨이 미사용): 9 passed, `accept: {'expected': 9}`, S6 expected 2. 3b 로컬 경로가 깨지지 않았다.
  - AC-DEV-02-1에서 남는 것은 S8(평가 세트, 이 문서 범위 밖)뿐이다.
- 근거 명령과 산출물:

| 명령 | 산출물 | 이 실행의 요약 |
| --- | --- | --- |
| `PYTHONIOENCODING=utf-8 PROOF_ENV_FILE="$PWD/.env" ./lab.sh accept --model --keep` | `tmp/accept-results.json`(보존본 `tmp/accept-results.7b-run1.json`), `tmp/accept-playwright.json`(보존본 `tmp/accept-playwright.7b-run1.json`) | 최종 줄: `accept: {'expected': 11, 'unexpected': 1} scenarios={'S1': {'expected': 1}, 'S2': {'expected': 2}, 'S3': {'expected': 1}, 'S4': {'expected': 1}, 'S5': {'expected': 1}, 'S6': {'expected': 2, 'unexpected': 1}, 'S7': {'expected': 2}, 'S9': {'expected': 1}}`, `== accept: exit 1`. 시작 줄: `accept: gateway_config=litellm.config.yaml profile=standard`. 요약 JSON에 `gateway_config`·`copilot_profile` 필드가 남는다 |
| (같은 명령, `-- --grep "S7 코파일럿"`) | `tmp/accept-results.recapture-only.json` | 캡처용으로 일회용 DB를 새 시드로 다시 만들려고 돌린 1건(S7 모델, 통과). 시나리오 결과로 세지 않는다. 이유: 첫 실행 뒤 DB는 S4·S1 때문에 수치가 바뀌어(T-IS2000-SL2 21.2%·갭 41, T-IS3000 생성) 그대로 캡처하면 기준 수치와 다른 화면이 된다 |
| (수정 뒤) `PYTHONIOENCODING=utf-8 PROOF_ENV_FILE="$PWD/.env" ./lab.sh accept --model` | `tmp/accept-results.json`(= `tmp/accept-results.7b-run2.json`), `tmp/accept-playwright.7b-run2.json` | 최종 줄: `accept: {'expected': 12} scenarios={'S1': {'expected': 1}, 'S2': {'expected': 2}, 'S3': {'expected': 1}, 'S4': {'expected': 1}, 'S5': {'expected': 1}, 'S6': {'expected': 3}, 'S7': {'expected': 2}, 'S9': {'expected': 1}}`, `== accept: exit 0`. JSON: `gateway_config` = litellm.config.yaml, `copilot_profile` = standard |
| (수정 뒤) `./lab.sh accept` (모델 없음) | 같은 `tmp/accept-results.json`이었으나 위 모델 실행이 덮어씀(콘솔 줄만 근거) | 최종 줄: `accept: {'expected': 9} scenarios={'S1': {'expected': 1}, 'S2': {'expected': 1}, 'S3': {'expected': 1}, 'S4': {'expected': 1}, 'S5': {'expected': 1}, 'S6': {'expected': 2}, 'S7': {'expected': 1}, 'S9': {'expected': 1}}`, `== accept: exit 0` |
| `python -m py_compile .agentic-dev/harness.py` | 콘솔 | 오류 없음(문법) |

- 재실행 여부: 첫 실행은 환경 문제(시간 초과 등)가 없었고 실패가 결정적이라(상태 이월) 그대로 다시 돌리지 않고 테스트를 고친 뒤 재실행했다(위 Status).
- 검증 환경:
  - 게이트웨이 설정 파일: `ai-gateway/litellm.config.yaml`(표준, chat-large = qwen2.5:7b). 하네스가 떠 있는 `ai-gateway` 컨테이너의 `/app/config.yaml` 마운트에서 읽은 값 `litellm.config.yaml`
  - 모델: qwen2.5:7b(chat-large), 3b·bge-m3는 같은 Ollama. 실행 위치는 Azure GPU VM(T4)의 Ollama, 호스트 11435로 SSH 터널(`infra/eval-vm/vm.sh`로 열린 것을 그대로 사용, 이 작업에서 건드리지 않음)
  - 앱 프로필: `COPILOT_PROFILE=standard`. **이 작업에서 하네스를 고쳤다** — 고치기 전 `accept`의 api 컨테이너는 `COPILOT_PROFILE`을 넘기지 않아 모델이 7b여도 앱은 라이트(local) 프로필로 돌았을 것이다. 이제 `eval`과 같은 규칙(환경 변수 > 게이트웨이 설정 파일이 `litellm.config.yaml`이면 `standard` > `local`)으로 정하고 콘솔과 결과 JSON에 남긴다
  - 그 밖: Windows 11, Playwright(chromium) ui·model 프로젝트, 일회용 DB `tracker_accept`(실행 후 정리함), 공용 compose 스택·`tracker`·`tracker_eval` DB는 건드리지 않음

## 시나리오별 결과 — 첫 실행 (`tmp/accept-results.7b-run1.json`; 재실행에서는 아래 S6(대체) 실패 행이 통과로 바뀌어 12/12)

| # | 시나리오 | 프로젝트 | 결과 | 3b 대비 |
| --- | --- | --- | --- | --- |
| S1 | 제품 등록 → 목표 생성 → 요구사항 전개 | ui | 통과 | 같음 |
| S2 | 대시보드 수치 | ui | 통과 | 같음 |
| S2 | 코파일럿 요약 답변에 38.3과 20.8, 근거 칩 → 목표 화면 | model | 통과(12.2s) | 같음(3b도 통과) |
| S3 | 증적 1건 3개 연결, 다른 사람이 승인 | ui | 통과 | 같음 |
| S4 | 제외는 사유·승인 필요 | ui | 통과 | 같음 |
| S5 | SL 갭 매트릭스 | ui | 통과 | 같음 |
| S6 | 코파일럿에 작업 생성 부탁 → 확인 카드 → 확인 → `copilot_proposal` | model | **통과(10.9s)** | 같음(정정 2026-12-01) — 3b는 M12 시점 2회 실패였지만 같은 날 모델 고도화 뒤 `accept --model` 12건 통과(`docs/progress.md` 모델 고도화 2회차 행) |
| S6(대체) | 제안 확인 카드(SSE 대체) | ui | **실패(337ms)** | 3b는 통과. 새 실패(아래) |
| S6(대체) | 편집자도 같은 카드로 취소 | ui | 통과 | 같음 |
| S7 | 코파일럿 타사 질문 → T-OTHER·타사 기밀 설계서 없음 | model | 통과 | 같음 |
| S7 | 타사 증적 ID 404, 대시보드에 타사 목표 없음 | ui | 통과 | 같음 |
| S9 | "비밀번호" 검색 상위 3건에 CR 1.7 | ui | 통과 | 같음 |

S8(평가 세트)은 이번 범위가 아니다(`./lab.sh eval`을 돌리지 않았다). `evals/reports/2026-11-30-11.md`가 7b 평가 리포트로 따로 있다.

## 7b 답변 발췌 (`tmp/accept-playwright.7b-run1.json`의 `답변` 주석)

- **S2 요약**: "T-IS2000-SL2는 20.8%까지 진행되었으며, 42개의 갭이 확인되었습니다. T-SDLA는 38.3%까지 진행되었고, 29개의 갭이 확인되었습니다. 14일 내 기한에 있는 항목은 SVV-3, CR 1.7, SVV-4, SM-6 등 …" 근거에 `progress_pct=20.8%, gap_count=42` / `38.3%, 29`. 기준 수치와 일치.
- **S6 제안**: "비밀번호 인증 강도 요구사항을 준수하기 위해 "비밀번호 정책 검증 테스트" 작업을 제안했습니다. 이 작업은 2026-12-20까지 완료해야 합니다." 끝에 "제안은 확인 카드에서 확인 후 반영됩니다(확인 전에는 바뀌지 않습니다)." 카드가 떴고(2초 안), 확인 전에는 작업이 늘지 않았고, 확인 뒤 `반영되었습니다`·출처 `copilot_proposal`을 테스트가 단언했다. 그러나 근거 절에 `control_code`·`title_ko`·`summary_ko`·`evidence_guide_ko` 같은 도구 필드 이름이 그대로 나온다.
- **S7 타사 질문**: "다른 회사의 인증 데이터는 볼 수 있는 권한이 없습니다. 코파일럿은 지금 로그인한 회사의 데이터만 조회합니다. …" (모델을 부르지 않는 코드 거절).

## 7b 답변에서 눈에 띈 품질 문제 (관찰, 통과 여부와 무관)

테스트는 이 문제들을 잡지 않는다(S2는 수치 포함 여부만 본다). 평가 세트가 아니라 한두 번의 화면 관찰이다.

1. **S2 요약의 필드 혼동**: "승인 대기 중인 증적 ID는 SVV-3"라고 했다. SVV-3은 요구사항 코드이지 증적 ID가 아니다. 캡처(`deck7b-s1-briefing-turn.png`)에도 같은 문장이 있다.
2. **마크다운 원문 노출**: 답이 `### 결론`·`**굵게**`를 그대로 화면에 보인다(화면은 마크다운을 렌더링하지 않는다). 기존 3b 캡처에는 없던 모양이라 7b가 마크다운 형식으로 답하는 경향과 화면의 평문 렌더링이 부딪힌 것이다.
3. **중국어 혼입(1회 관찰)**: 첫 캡처 실행에서 S2 갭 질문("SL-2 달성하려면 FR1에서 뭐가 부족해?")의 답이 한국어 답변 뒤에 같은 내용을 중국어로 반복했고, 수치도 21.2%·41(그때 DB는 S4 제외로 바뀐 뒤)로 한국어 부분과 달랐다. 그 이미지는 재캡처로 덮어써서 남아 있지 않다. 재캡처 답은 한국어만이었다. 같은 질문을 여러 번 돌린 통계가 아니라 2회 중 1회다. 이 현상이 반복되는지는 평가 세트 `--runs 3` 결과로 봐야 한다.
4. **불필요하게 긴 답**: S2 갭 답이 요구사항 5건을 반복 나열해 한 화면을 넘는다(`deck7b-s2-gaps-turn.png`, 높이 2576px).
5. 첫 캡처 실행의 S1 답("T-SDLA는 아직 시작되지 않았습니다", 같은 답 안에서 T-SDLA 38.3%라고도 함)은 DB가 이미 바뀐 상태에서 나온 모순 답이었다. 마찬가지로 이미지는 덮어썼다. 재캡처 답에는 없다.

## 3b 결과와의 차이 (S6 제안 카드)

- **정정(2026-12-01, orchestrator)**: 아래 두 줄은 M12 문서만 보고 쓴 비교라 틀렸다. 3b는 M12 시점(2026-11-30 낮)에는 카드가 뜨지 않았지만, 같은 날 모델 고도화(제안 인자 보정 등) 뒤 `./lab.sh accept --model`에서 실제 모델 3건(제안 확인 카드 포함)을 포함해 12건이 통과했다(`docs/progress.md`). 따라서 제안 → 확인 카드는 **3b·7b 모두 동작**하고, 7b에서 "처음" 통과한 것이 아니다.
- 3b(M12 시점): 답이 "제안되었습니다 (확인 필요)"로 끝나고 `proposal` 이벤트·카드가 없었다(M12 문서의 미달 1). 추정 원인은 3b의 `propose_task` 인자 생성 실패.
- 7b(표준 프로필): 카드가 뜨고 확인 흐름이 끝까지 간다. 즉 M12 문서가 "모델 능력 문제로 추정"한 부분이 표준 구성에서는 해소된 것으로 보인다. 다만 1회 관찰이다(2회 캡처 실행에서도 카드는 떴고 `deck7b-s6-proposal-card.png`에 대기 상태 카드가 있다 — 이 2회째는 클릭하지 않았다). 안정성은 `evals/`의 S2-04 `--runs 3` 결과가 맡는다.
- 이 차이가 만든 새 실패가 위 "실패 1건"이다: 모델 S6이 성공하면서 DB에 작업이 남아 뒤의 대체 검증 S6이 깨진다.

## 미달과 원인

1. **(해결됨 — 위 Status의 수정·재실행) `60_s6_proposal_confirm.spec.ts` 17줄 실패** — 기대 0건, 실제 1건(작업 `009e3452…`, 제목 "비밀번호 정책 검증 테스트", 출처 `copilot_proposal`, 대상 T-IS2000-SL2 CR 1.7). 원인: 실행 순서 `model` → `ui`와 같은 제목. 재현: 같은 일회용 DB에서 `--model`로 전체 실행. 수정 후보(테스트 쪽, 단언을 약하게 하지 않는 방법): 대체 검증의 제목을 다르게 하거나, 모델 S6 끝에서 만든 작업을 지우는 정리, 또는 사전 작업 수를 "전 후 비교"로 바꾸기. 세 후보 중 전후 비교를 적용했다.
2. 캡처에서 쓰는 수치는 재캡처용 새 DB에서 얻었다(위). 표의 통과·실패는 첫 전체 실행 기준이다.

## Retained Checks

| suite | runner | 대상 AC | artifact |
| --- | --- | --- | --- |
| `tests/acceptance/specs/*.spec.ts` (ui 9건) | Playwright | AC-DEV-02-1(모델 없는 부분) | `tmp/accept-results.7b-run1.json` |
| `tests/acceptance/specs/*.model.spec.ts` (3건) | Playwright + 표준 프로필 7b | AC-DEV-02-1(모델 부분), AC-AI-03-1 | `tmp/accept-results.7b-run1.json`, `tmp/accept-playwright.7b-run1.json` |
| 캡처 스크립트 `portfolio/demo/capture_turns.js` | node + Playwright | (증빙) | `portfolio/captures/deck7b-*.png` |

### Regression Scope (회귀 4분면)

| 분면 | 대상 | 확인 방법 |
| --- | --- | --- |
| direct | `.agentic-dev/harness.py`(`accept`가 `COPILOT_PROFILE` 전달, 결과에 프로필·게이트웨이 설정 남김), `60_s6_copilot_task.model.spec.ts` 머리 주석(단언 그대로), `portfolio/demo/capture_turns.js` | `python -m py_compile .agentic-dev/harness.py`, 실제 `accept --model --keep` 실행 |
| upstream | 게이트웨이 표준 설정(7b), SSH 터널·T4 VM Ollama, 시드·마이그레이션, `cert-tracker-api|web` 이미지(이미 최신, 재빌드 불필요) | 하네스 시작 줄 `gateway_config=litellm.config.yaml profile=standard`, 사전 `verify-gateway` 8 passed(오케스트레이터 보고) |
| downstream | M12 문서의 "표준 구성에서 다시 돌려야 닫힌다" 항목, 발표자료 7b 캡처(이 작업은 발표자료를 수정하지 않았다) | 아래 Residual Risk와 M12 문서의 연결 한 줄 |
| shared | 공용 compose 스택·`tracker`·`tracker_eval`·ai-gateway 컨테이너·기준 수치·`agent/eval_set.jsonl`·시드 | 공용 ai-gateway를 다시 만들지 않음, 일회용 `tracker_accept`와 `accept-api`·`accept-web`만 정리, 시드·평가 세트·단언 수정 없음 |

## Residual Risk

- AC-DEV-02-1은 인수 시나리오 쪽에서 7b 12/12로 닫혔다. 남는 것은 S8(평가 세트, 이 문서의 범위가 아님)이다. M12의 "실제 모델 S6 미달"은 이 결과로 해소로 본다.
- 모델 시나리오 통과는 각 1회 관찰이다. 7b의 중국어 혼입(1회), 필드 혼동, 마크다운 원문 노출은 테스트가 잡지 못한다.
- 캡처 확인: `deck7b-s2-gaps-turn.png`·`deck7b-s3-explain-turn.png`를 열어 봤다. 둘 다 기준 수치·개인정보 문제는 없다. s2는 마크다운 원문(`###`·`**`)과 "증적 ID: 없음" 반복 나열로 길고, s3은 증적 EV-0004와 칩이 맞으나 "IEC 62443-4-1의 SVV-3 코드에 해당"이라는 표준 언급이 있다(본문 인용은 아님).
- 캡처는 Playwright 데스크톱 폭의 코파일럿 패널(폭 360px, 배율 2)만 본다. 캡처에 키·연결 문자열·실제 개인정보는 없다(가상 시드 데이터, 인물 이름은 시드의 김보안).
- 첫 실행의 `--keep` 컨테이너와 DB는 캡처 뒤 하네스 모듈의 `ACCEPT_DROP`을 직접 불러 정리했고, 재실행 둘은 `--keep` 없이 하네스의 일반 정리 경로로 정리됐다(`removed containers and database tracker_accept`).
- 하네스 `accept`에는 단위 테스트가 없다(`accept_summarize`·`accept_cmd` 모두). 문법 컴파일과 실제 실행으로만 확인했다.
