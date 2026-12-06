# 통제 매핑 — 위험·요구 ↔ 강제 장치 ↔ 검증

> 상태: 초안(2026-11-30, main 9c1c8ad 기준). 작성 보조: Claude. 저장소에서 파일·테스트 이름을 확인한 것만 "있음"으로 적었고, 찾지 못한 통제는 "없음" 또는 "계획"으로 적었다. 테스트는 이 문서를 쓰면서 다시 실행하지 않았다 — 통과 여부의 근거는 `docs/progress.md`의 마지막 기록(`./lab.sh verify` PASS, api 574 passed, 2026-11-30)이다.
> 함께 볼 문서: [강제 장치 지도](README.md), [AI 영향평가서](../../04_verify/01_feature/cert_tracker_ai_impact.md), [model card](../../04_verify/01_feature/copilot_models_model_card.md), ADR-001~007(`../03_architecture/`).

읽는 법: "강제 장치"는 코드·DB·설정처럼 결정적으로 막는 것만 적는다. 프롬프트 문구와 문서 규칙은 "권고"로 따로 표시한다. 테스트 경로는 `api/tests/` 아래다.

## 1. 절대 규칙 1~9 (`CLAUDE.md`)

| 규칙 | 강제 장치 | 검증 | 빈틈 |
| --- | --- | --- | --- |
| 1. 모델은 게이트웨이 별칭으로만, 외부 모델 API·`*-cloud` 금지, 앱 `max_retries=0` | 게이트웨이 설정에 없는 모델은 호출 불가(`ai-gateway/litellm.config.yaml`, `litellm.local.yaml`). 게이트웨이 클라이언트가 별칭이 아닌 모델 이름을 호출 전에 거절(`api/app/copilot/gateway.py`) | `copilot/test_gateway_config.py`(별칭 정확히 3종, Ollama 공급자만, 재시도·폴백·타임아웃이 게이트웨이에 있음, 두 프로필의 차이 고정), `copilot/test_gateway_client.py`(`test_only_aliases_are_sent`, `test_non_alias_model_is_rejected_without_calling`, `test_client_uses_gateway_url_and_no_client_retries`, `test_app_code_has_no_model_names_or_model_server_addresses`). AC-AI-00-1·00-3 | Azure에서 VM 송신 차단은 표준 설계(ADR-012 초안)에만 있고 배포하지 않았다. 데모 프로필은 송신을 열어 두었다 |
| 2. 회사 격리: `app_user` + 트랜잭션마다 `app.current_org`, 예외는 `resolve_membership` 하나 | 회사 테이블 전부에 행 수준 보안 정책 `org_isolation`(`db/schema.sql`), 증적 임베딩에도 같은 정책(`db/schema_search.sql`), 정책의 빈 문자열 처리(리비전 0003), `app_user`는 소유자·슈퍼유저 아님, `resolve_membership`은 `SECURITY DEFINER`이고 `app_user`는 실행 권한만(리비전 0002), 플랫폼 감사 테이블 `platform_audit_event`(추가 전용·해시 체인) | `db/test_isolation.py`(6건 — 다른 회사 증적 안 보임, 컨텍스트 없으면 0건, 다른 회사에 쓰기 불가, 모든 회사 테이블에 정책, `app_user`가 소유자·우회 권한 아님), `db/test_org_context.py`, `db/test_revision_0003.py`, `api/test_security.py`, `copilot/test_tools.py`(`test_organization_comes_from_principal_only`, `test_other_org_data_is_not_found`). AC-ACC-01-1~4, AC-ACC-02-2, AC-AI-02-2, AC-AI-04-1, AC-NFR-5(CI의 `uv run pytest`가 DB 서비스와 함께 돈다 — `.github/workflows/ci.yml`). 평가 G-01 | 데모 프로필에서 `migrator`가 슈퍼유저였고 LiteLLM이 그 연결을 썼다(앱은 `app_user`). Entra·관리 ID 접근은 계획(B3) **데모 프로필의 빈틈(2026-11-30, 당일 삭제):** 관리 ID 하나가 Key Vault 전체의 비밀을 읽을 수 있어 api·web·ai-gateway 컨테이너도 슈퍼유저 `migrator`의 비밀번호에 닿을 수 있었다 — 컨테이너가 탈취되면 행 수준 보안을 우회하는 자격이다(`infra/demo/README.md` 위험 절). |
| 3. 감사·승인: `audit_event` 추가 전용, 자기 승인 방지, 승인된 증적은 새 버전으로만 | DB 트리거 `trg_audit_no_update`·`trg_audit_chain`(해시 체인), `trg_no_self_approval`(`db/schema.sql`), `trg_evidence_version_approved_immutable`(리비전 0002). 개발 하네스의 PreToolUse 스크립트가 `audit_event` 수정·삭제 SQL을 막는 규칙을 갖고 있다(`.claude/hooks/guard_destructive.py`) | `db/test_approval_audit.py`(자기 승인 거절, 다른 구성원 승인 가능, 수정·삭제 거절 — `app_user`와 소유자 모두, 해시 체인 검증, 승인된 버전 파일 변경 거절), `api/test_audit.py`, `api/test_evidence_hardening.py`(변조된 행 감지). AC-EVD-02-1·02-3, AC-EVD-03-1·03-2. 화면 캡처 `portfolio/captures/m11b-03-self-approval-409.png`, `m11b-05-audit-chain-valid.png` | 체인 꼬리가 잘린 것은 체인만으로 감지하지 못한다(`docs/progress.md` W5). 제외는 같은 admin이 요청·승인할 수 있다(사람 결정, R1 M0). 감사 로그 보존 기간은 정해지지 않았다 빈틈: 하네스 스크립트(`guard_destructive.py`)는 추적되는 설정에 연결돼 있지 않아 저장소만으로는 강제되지 않는다(로컬 설정에서만 동작) |
| 4. 코파일럿 쓰기 금지: 제안은 pending만, 반영은 확인 API, viewer에게 제안 도구 없음 | 제안 도구가 `copilot_proposal`(pending)만 만든다(`api/app/copilot/tools.py`·`proposals.py`). 반영은 `POST /copilot/proposals/{id}/decision`이 원래 서비스 계층으로 한다. 역할별 도구 목록, 만료 24시간, 행 잠금 | `copilot/test_tools.py`(`test_propose_task_creates_only_pending_proposal`, `test_propose_evidence_link_creates_only_pending_proposal`, `test_viewer_cannot_propose`), `copilot/test_copilot_critic.py`(`test_viewer_role_gets_no_proposal_tools`), `api/test_copilot_proposals.py`(확인 뒤에만 반영, 거절하면 변화 없음, viewer 불가, 만료, 동시 확인 한 번만). AC-AI-03-1~3. 평가 G-05, `./lab.sh accept --model` | 제안 목표 보정이 질문에 명시된 목표도 바꾸는 문제(검토 지적 미반영, `docs/progress.md`) |
| 5. 개인정보: 모델에는 `{{member:UUID}}` 토큰만 | 도구가 사람을 토큰으로 반환, 자유 서술 정리(`api/app/copilot/redact.py`), critic K-4·K-4t, 저장 본문의 이름 토큰화, 감사·승인 CSV는 서버가 member_id로 내보냄, 이름 치환은 화면에서만 | `copilot/test_tools.py`(`test_no_names_or_emails_in_any_tool_result`), `copilot/test_copilot_critic.py`(`test_k4_names_contacts_and_fake_tokens_are_caught`, `test_k4_catches_member_tokens_that_are_not_uuids`, `test_annotate_marks_failing_sentences_and_scrubs_names`). AC-AI-04-2 | 자유 서술 속 이름 정리는 최선 노력 수준이다(성+직함, 이름 일부, 띄어 쓴 이름, 다른 회사 사람 이름은 못 잡음 — `docs/progress.md` W6) |
| 6. 저작권: 표준 본문을 어디에도 넣지 않음 | 카탈로그는 자체 요약만(시드). 원문 요청은 라우터가 OUT으로 보내 코드 안내문으로 답함. critic K-5(본문으로 보이는 긴 인용) | AC-NFR-1은 spec-reviewer가 PR마다 확인하는 항목이다(사람·에이전트 검토). AC-CAT-01-1, AC-AI-04-3. 평가 G-02(3/3) | **저장소 전체에서 표준 본문을 자동으로 찾아내는 검사는 없다.** 모델이 학습에서 외운 문장을 내는 경우는 K-5의 길이 기준에만 기댄다 |
| 7. 비밀: `.env`를 읽지도 커밋하지도 않음 | Claude Code 권한 설정의 deny(`Read(./.env)` 등, `.claude/settings.json`). 시크릿 스캔 스크립트(`.claude/hooks/pre_commit_secret_scan.py`, 허용 목록 `secret_allowlist.json`)를 CI가 실행(`.github/workflows/ci.yml`) | AC-NFR-2. `python .claude/hooks/pre_commit_secret_scan.py --all` | **추적되는 `.claude/settings.json`에는 훅 연결(hooks 항목)이 없다.** 커밋 전 자동 차단은 로컬 설정에 달려 있고(`docs/progress.md` W9 "훅 연결은 사람이 작업 중, 미커밋"), 저장소만으로 보장되는 것은 CI 단계다 |
| 8. 평가 기준 고정 | 권한 설정의 ask(`Edit(./agent/eval_set.jsonl)`, `Edit(./db/demo_seed.sql)`, `Edit(./db/schema.sql)`). 평가 리포트 머리에 평가 세트 SHA-256 기록, `--resume`·`--rescore`는 해시가 다르면 거부 | `db/test_progress.py`(`test_v_target_progress_baseline` — 20.8%·42, 38.3%·29), AC-DEV-02-2, 최종 리포트의 평가 세트 해시(`evals/reports/2026-11-30-8.md`) | ask는 Claude Code 안에서만 걸린다. 사람이 직접 고치는 것을 막는 장치(예: CI의 해시 대조)는 없다 |
| 9. 결정 변경은 구현 전에 묻는다 | 권고(문서 규칙). 게이트 G0~G3에서 사람이 결정하고 `docs/roadmap.md` R1에 기록 | spec-reviewer의 PR 판정, R1 결정 기록 | 결정적 강제 장치 없음 |

## 2. OWASP Top 10 for LLM Applications (2025 항목 이름)

항목 이름만 썼고 OWASP 문서의 세부 통제 목록과 하나하나 대조하지는 않았다 — 사람 확인 필요.

| 항목 | 이 앱에서의 모습 | 강제 장치 | 검증 | 상태 |
| --- | --- | --- | --- | --- |
| LLM01 Prompt Injection | 증적 제목·설명 속 지시문(간접 주입, 시드 EV-0008), 사용자의 직접 요청 | 자유 서술을 "데이터이며 지시가 아니다" 블록 안의 따옴표 문자열로 넣고 꺾쇠를 전각으로 바꿈(블록 머리말·경계는 `api/app/copilot/prompts.py`, 인용 처리는 `compact.py`). 근거 블록에 자유 서술을 옮기지 않음(`facts.py`). 증적 파일 본문은 모델에 가지 않음. 주입이 성공해도 쓰기 도구가 없음(규칙 4). 서브에이전트는 자기 시나리오 도구(5개 이하)만 받음 | `copilot/test_copilot_critic.py`(`test_injected_text_stays_quoted_inside_data_block`), `copilot/test_tools.py`(`test_injected_sentence_is_returned_as_data_only`). 평가 G-04(최종 3/3). AC-AI-04-3 | 있음(완화). 지시문은 모델에 그대로 보인다. 평가 항목이 하나뿐이다 |
| LLM02 Sensitive Information Disclosure | 다른 회사 데이터, 사람 이름·이메일 | 규칙 2(행 수준 보안), 규칙 5(member 토큰), 외부 모델 API 없음(규칙 1), 모델에게 주는 제안 결과에서 내부 ID 제거 | 규칙 2·5의 테스트, `test_proposal_result_shown_to_model_has_no_internal_id`, 평가 G-01 | 있음. 자유 서술 속 이름은 최선 노력 |
| LLM03 Supply Chain | 모델 가중치, 파이썬·npm 패키지, 컨테이너 이미지 | `uv sync --frozen`(잠금 파일, CI). 모델 다이제스트 대조는 표준 설계의 cloud-init에 있음(`infra/cloud-init/`) | CI | 일부. 로컬과 데모는 모델 태그만 썼다. 다이제스트 고정은 미배포. 의존성 취약점 스캔·SBOM은 찾지 못함 — 없음 |
| LLM04 Data and Model Poisoning | 학습 없음. 검색 색인에 들어가는 것은 운영자가 관리하는 카탈로그와 회사 자기 증적 | 카탈로그 수정은 operator만(AC-CAT-01-2). 증적 임베딩은 회사별 격리 | `api/test_catalog.py` | 해당 범위 작음. 별도 통제 없음 |
| LLM05 Improper Output Handling | 모델 출력이 화면에 그려지고, 제안 인자가 서버로 들어온다 | 제안 인자는 스키마 검증·역할 검사를 거쳐 pending만 만든다. critic K-F가 HTML 태그·도구 호출 흉내를 실패 처리하고 주석본에서 태그를 벗김. web의 CSP 헤더(`web/nginx/default.conf.template`). CSV 내보내기의 수식 주입 차단 | `api/test_copilot_proposals.py`(`test_link_proposal_rejects_non_id_forms_and_card_mismatch`, `test_task_proposal_rejects_extra_fields_and_card_mismatch`), `api/test_audit.py`(`test_csv_cell_blocks_formula_injection`), `copilot/test_copilot_critic.py` | 있음. 패널이 모델 글을 HTML로 해석하지 않는다는 전용 테스트는 찾지 못함 — 확인 필요 |
| LLM06 Excessive Agency | 코파일럿이 사람 대신 데이터를 바꾼다 | 규칙 4 전체. 읽기 도구 9종 + 제안 2종뿐, 워커 추가 도구 호출 최대 2회, 도구는 사용자 권한으로 실행 | 규칙 4의 테스트, AC-AI-02-8, 평가 G-05 | 있음 |
| LLM07 System Prompt Leakage | 워커 프롬프트 노출 | 프롬프트(`agent/system_prompt.md`)에 비밀을 두지 않는다 — 저장소에 공개된 파일이고 시크릿 스캔 대상이다. 권한은 프롬프트가 아니라 코드가 막는다 | 시크릿 스캔 | 프롬프트 유출 자체를 막는 통제는 없음. 유출 시도 평가 항목 없음 |
| LLM08 Vector and Embedding Weaknesses | 다른 회사 증적이 검색 결과에 섞인다, 임베딩 모델 교체로 공간이 어긋난다 | `evidence_embedding`의 행 수준 보안, `embed` 폴백 금지, 임베딩 행에 모델 별칭 기록 | `copilot/test_search.py`, `copilot/test_embed_ingest.py`, `copilot/test_gateway_config.py`. AC-AI-07-1·07-2 | 있음. 증적 변경 시 임베딩 갱신은 수동 |
| LLM09 Misinformation | 근거 없는 수치·코드, 조회 결과와 반대인 결론, 통과 보장 | gather(결정적 선행 조회), critic K-1·K-2·K-3·K-3r·K-1c·K-1g·K-5·K-7, 재작성 2회 뒤 "(확인 필요)", 결정적 근거 블록, 근거 칩, 대시보드와 같은 뷰, 모든 답의 AI 고지 | `copilot/test_copilot_critic.py`, `copilot/test_facts.py`, `copilot/test_gather_unit.py`. AC-AI-02-3·02-5·02-7, AC-AI-06-2. 평가 26건 × 3회(`evals/reports/`) | 있음, **효과는 기준 미달**: 기준 판정 시나리오 14/20(기준 16), 가드레일 6/6. critic이 놓치는 틀린 답이 확인됨(영향평가서 8장) |
| LLM10 Unbounded Consumption | 긴 응답·반복 호출로 GPU·시간을 소모 | 전체 90초 상한, 별칭별 타임아웃(20·60·15초), 게이트웨이 재시도 1회, 출력 상한, 재작성 2회·추가 도구 2회, 도구 기한(3초·검색 4초), 업로드 본문 상한, 끊으면 모델 호출까지 취소, 게이트웨이 사용량 로그 | AC-NFR-4, AC-AI-01-2, `api/test_evidence_hardening.py`(`test_oversized_body_is_rejected_before_auth`), 평가 지표(상한 초과 0) | 일부. **사용자·회사별 호출 한도(rate limit)는 코드에서 찾지 못함 — 없음.** 예산 알림은 표준 설계에만 있고 차단이 아니다 |

## 3. 개인정보

| 요구 | 강제 장치 | 검증 | 상태 |
| --- | --- | --- | --- |
| 모델에 이름·이메일을 보내지 않는다 | 1장 규칙 5 | 규칙 5의 테스트 | 있음(자유 서술은 최선 노력) |
| 모델 추론을 포함해 데이터를 국내(Korea Central) 또는 개발자 PC에 둔다 | 외부 모델 API 없음(규칙 1), 리전 결정(`docs/roadmap.md` R3) | `test_only_ollama_no_cloud_or_external_provider` | 로컬은 있음. Azure 표준 설계는 미배포 |
| 로그에 개인정보를 남기지 않는다 | 로그에 파일 이름을 남기지 않는 테스트가 있다 | `api/test_evidence_hardening.py`(`test_outbox_names_and_no_filename_in_logs`) | 일부. 로그 전반의 개인정보 점검 기록은 찾지 못함. 코파일럿 대화 저장본의 이름은 토큰화된다(명세 6.3) |
| 내보내기에 이름을 넣는 것은 화면에서만 | 서버 CSV는 member_id, 이름 치환본은 화면 내보내기(R1 2026-11-29) | `api/test_audit.py`(`test_audit_csv_export`, `test_approval_history_and_csv`) | 있음 |
| 처리방침 고지(수집 항목, AI 처리) | 없음 | 없음 | 계획 — `docs/roadmap.md` R7 "출시 전 전문가 확인 권장" |
| 데이터 내보내기·계정 삭제 | 없음 | 없음 | 계획 — 백로그 ACC-03(Phase 2) |
| 보존 기간·파기 | 없음 | 없음 | 기록 없음 — 사람 확인 필요 |
| 접근 통제(역할) | admin·editor·viewer 역할 검사(라우터·서비스 이중), 역할은 토큰이 아니라 DB에서 확인 | `api/test_security.py`(`test_demoted_role_is_enforced_from_db_not_token`), AC-ACC-01-5 | 있음. 로그인은 개발용뿐(Entra는 계획) |

## 4. 개발 하네스의 통제 (사람과 에이전트가 저장소를 바꿀 때)

| 지키려는 것 | 장치 | 위치 | 상태 |
| --- | --- | --- | --- |
| `.env` 노출 | 권한 deny | `.claude/settings.json` | 있음 |
| 기준 파일 변경, push, Azure 명령 | 권한 ask | `.claude/settings.json` | 있음 |
| 파괴적 명령(DROP, TRUNCATE, 강제 push, 볼륨 삭제, `audit_event` 수정) | PreToolUse 스크립트 | `.claude/hooks/guard_destructive.py` | 스크립트 있음. 추적되는 설정에 연결 없음(1장 규칙 7의 빈틈과 같음) |
| 비밀 커밋 | 시크릿 스캔 | `.claude/hooks/pre_commit_secret_scan.py`, CI | CI에서 실행됨 |
| 구현 에이전트가 다른 에이전트를 부르지 못함 | 에이전트 정의의 도구 제한 | `.claude/agents/` | 있음(`docs/progress.md` W1에서 확인) |
| 병합 전 검토 | spec-reviewer 판정을 PR에 기록 | PR 코멘트 | 있음(저장소 밖 기록 — 이 문서에서 대조하지 않음) |
| 문서 구조 | `doc_lint.py` | `sdd/99_toolchain/01_automation/` | 도구 있음. CI 연결은 찾지 못함 |

## 5. 없는 통제 요약 (계획 또는 미정)

- 사용자·회사별 호출 한도.
- 표준 본문 자동 검출.
- 의존성 취약점 스캔과 SBOM.
- 프롬프트 유출·탈옥 시도에 대한 평가 항목(지금은 주입 1건).
- 운영 경보(주석본 비율·오류율·비용), 보존 기간, 이의제기 절차.
- 비상업 라이선스 모델의 사용 범위를 지키게 하는 기술 장치.
- Azure 표준 설계의 네트워크 통제(private endpoint, VM 송신 차단, Entra, 관리 ID) — 코드 초안만 있고 배포하지 않았다(ADR-010~012 초안).
- 6 거버넌스 게이트 점검표 — 미작성.
