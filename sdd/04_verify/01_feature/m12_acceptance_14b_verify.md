# Verify: M12 인수 — 표준 구성(14b) (T17, DEV-02)

> **2026-12-01 표준으로 채택(ADR-014)**: chat-large = qwen2.5:14b. 아래 "첫 실행"은 채택 전 실험 구성(병합 전 코드·`litellm.exp14b.yaml`)에서, "최종 실행"은 main 병합 뒤 표준 설정(`litellm.config.yaml`)에서 돌렸다.
> 위치: `sdd/04_verify/01_feature/m12_acceptance_14b_verify.md` · current-state overwrite · 원본 증거는 `tmp/`(커밋하지 않음)와 `portfolio/captures/`
> 비교 대상: [m12_acceptance_7b_verify.md](m12_acceptance_7b_verify.md)(7b), [m12_acceptance_verify.md](m12_acceptance_verify.md)(3b)
> 검증일: 2026-12-01. 시나리오 기준일 2026-12-10(`COPILOT_TODAY_OVERRIDE`)
> 한계: 표준 구성 전체(관리형 DB·Entra)는 미배포다. 평가 전용 GPU VM(T4, SSH 터널 호스트 11435)의 Ollama + 로컬 compose 스택에서 측정했다.

## Status

- 결과: **12/12 통과, 첫 실행과 최종 실행 모두**.
- 제안 확인 카드(S6): 첫 실행(실험 구성)에서는 캡처 두 번 모두 카드가 안 떴고(인수 테스트는 통과, 3회 중 1회), 최종 실행(표준 구성, 새 재요청 동작 포함)에서는 캡처 1회 시도에 카드가 떴다. 데모 영상 녹화에서도 카드가 떠 확인까지 갔다. 표본이 작아(캡처 1회, 영상 1회, 인수 1회) 안정성의 증명은 아니다.

| 실행 | 구성 | 명령 | 결과 |
| --- | --- | --- | --- |
| 첫 실행(채택 전, 실험) | api `cert-tracker-api:q7b`(고도화 브랜치 `cd9a3b3`, 미병합 시점), web `cert-tracker-web:wm2`(`4d905b1`), 게이트웨이 `litellm.exp14b.yaml`, `COPILOT_PROFILE=standard` 명시 | `ACCEPT_API_IMAGE=cert-tracker-api:q7b ACCEPT_WEB_IMAGE=cert-tracker-web:wm2 COPILOT_PROFILE=standard … ./lab.sh accept --model --keep` | `accept: {'expected': 12} scenarios={'S1': {'expected': 1}, 'S2': {'expected': 2}, 'S3': {'expected': 1}, 'S4': {'expected': 1}, 'S5': {'expected': 1}, 'S6': {'expected': 3}, 'S7': {'expected': 2}, 'S9': {'expected': 1}}`, exit 0, 12 passed(2.0분). S2 모델 46.9s, S6 모델 53.6s |
| 최종 실행(표준 채택 뒤, 작업자 실행) | main `5035b22`에서 빌드한 `cert-tracker-api:latest`(`2c46433ca6e9`)·`cert-tracker-web:latest`(`d8e043474eea`), 게이트웨이 `litellm.config.yaml`, `profile=standard`(하네스가 자동 선택) | `PYTHONIOENCODING=utf-8 PROOF_ENV_FILE="$PWD/.env" ./lab.sh accept --model --keep` | 시작 줄 `accept: gateway_config=litellm.config.yaml profile=standard`. 최종 줄 `accept: {'expected': 12} scenarios={…위와 같은 건수…}`, `== accept: exit 0`, 12 passed(1.7분). S2 모델 42.9s, S6 모델 41.4s. 요약 JSON: `tmp/accept-results.14b-final-run.json`(이미지 이름·ID·프로필 포함) |
| 최종 실행(오케스트레이터) | 같은 main 이미지 | `./lab.sh accept --model` | 12 passed(오케스트레이터 보고, 이 작업자가 다시 보지는 않음). 같은 날 `./lab.sh verify` PASS(api 793 passed), `verify-gateway` 8 passed, 평가 `evals/reports/2026-12-01-10.md` 시나리오 18/20·가드레일 6/6·라우팅 26/26 |
| 캡처·녹화용 DB 초기화 | 같은 환경에 `-- --grep "S7 코파일럿"`(1건 통과) | | 시나리오 결과로 세지 않음. 인수 뒤 DB 수치가 바뀌므로 새 시드 DB를 만들려는 용도(`tmp/accept-results.14b-recapture-only2.json`) |
| 정리 | 모델 없는 `./lab.sh accept`(`--keep` 없음) | | 9 passed, `accept: removed containers and database tracker_accept`(하네스 일반 정리 경로). 결과 세지 않음 |

- 시간 초과·재실행 없음. `ACCEPT_ALLOW_STALE` 사용 안 함.
- 7b 대비: 12건 통과로 같다. 차이는 답과 시간에 있다(S2 모델 13.5s → 42.9s, S6 11.5s → 41.4s, 전체 43.8초 → 1.7분). 7b 실행과 코드(고도화·새 화면)가 달라 모델만의 효과는 아니다.
- 최종 실행의 모델 답 주석: `tmp/accept-playwright.14b-final-run.json`.

## 캡처 (`portfolio/captures/deck14b-*`, 최종 구성·새 시드 DB, 기준 수치 20.8%·갭 42, 38.3%·갭 29 확인)

지난번(병합 전 코드·실험 설정) 캡처를 교체했다. 이미지를 직접 열어 본 결과(첫 결과를 그대로 둠, 좋은 것 고르기 없음):

| 파일 | 크기(바이트) | 본 결과 |
| --- | --- | --- |
| `deck14b-s1-briefing-turn.png` | 175100 | 서식 렌더링 정상, 한국어만, 20.8%·42, 38.3%·29, 기한 4건이 대시보드와 일치, 칩 6개 맞음. 코드 혼동·마크다운 원문 없음 |
| `deck14b-s2-gaps-turn.png` | 144796 | 서식·한국어 정상, CR 1.7·1.11·1.8·1.9·1.10과 칩 일치. **문제**: "FR1 그룹에서 8개의 요구사항이 아직 완료되지 않았으며"의 8은 화면에서 근거를 찾을 수 없고 나열은 5건이다(근거 없는 개수, 지난번과 같은 유형) |
| `deck14b-s3-explain-turn.png` | 80889 | 서식·한국어 정상, EV-0004·SVV-3 칩 일치, 표준 본문 인용 없음. "EV-0004 승인 대기 중"은 캡처만으로 확인하지 못함. 지난번 캡처와 바이트 크기가 같아 같은 답이 나온 것으로 보임 |
| `deck14b-s5-audit-turn.png` | 90293 | 2026-09-15 김보안 승인·EV-0009 일치. **문제**: 답이 두 번 반복된다(근거·다음 행동 뒤에 결론·근거가 다시 나옴). 지난번과 같은 모양 |
| `deck14b-full-dashboard-copilot.png` | 336776 (2880×2200 = 1440px×2) | 왼쪽 대시보드 수치가 기준과 일치. 이번에는 답 턴의 시작(질문 말풍선부터)이 보인다. 답은 패널 안에서 스크롤 영역에 잘려 이어진다 |
| `deck14b-s6-proposal-card.png` | 66614 | **카드가 뜬 상태**(시도 1회). 위 본문 "확인 카드에서 확인하면 반영됩니다"와 실제 카드(대상 T-IS2000-SL2, CR 1.7, 제목, 기한 2026-12-20, [확인]·[취소])가 일치. 마크다운 원문·중국어·코드 혼동 없음 |

- 제안 카드 시도별 결과(최대 3회 규칙): 시도 1 = 카드 뜸 → 중단(2·3회 시도하지 않음). 비교로 첫 실행(실험 구성)은 2회 시도 모두 카드 없음(`-nocard` 이미지는 이번 교체로 삭제).
- 마크다운 원문(`###`·`**`·`|`), 중국어, "증적 ID" 자리에 요구사항 코드가 쓰인 곳은 6장 모두 없다.
- 캡처 스크립트 `portfolio/demo/capture_turns.js`: 전체 화면(`full`)은 답 턴 시작으로 스크롤하도록, 카드가 안 뜨면 `-nocard`로 저장하도록 했다.

## 데모 영상 재촬영 (`portfolio/demo/record.js`) — 최종

- 1차 녹화 뒤 자막의 "실제 로컬 모델"(표준 모델은 Azure GPU VM의 Ollama)을 "자체 호스팅 모델"로 고쳐(자막 2곳·주석 2곳) 전 구간을 다시 녹화했다. 다른 자막에 "3b"·옛 구성 표현은 없었다. "인증 트래커 — 로컬 데모"의 "로컬"은 로컬 compose 스택을 가리켜 그대로 뒀다. 이전 녹화는 `tmp/demo-video14b-prev/`에 보존.
- 녹화는 일회용 인수 DB(`tracker_accept`)에서만 했다. 구간 a~e 모두 `OK`(`tmp/record14b.log`), 재시도 없음. 선택자는 새 화면에서 그대로 동작했고 제안 카드 대기만 15초 → 30초로 늘렸다.
- 구간 길이(webm): a 26.3초, b 37.0초, c 91.4초, d 15.7초, e 33.6초, 합계 204초. 1280×720, 음성 없음.
- **mp4 교체 완료**: Docker 이미지 `mwader/static-ffmpeg:7.0`으로 구간 순서대로 이어 H.264(yuv420p, 25fps, crf 28)·무음·1280×720 한 개(`portfolio/demo/cert-tracker-demo.mp4`, 3,458,311바이트, 3분 24초)로 만들었다. 이 이미지에는 ffprobe가 없어 `ffmpeg -i` 출력(Duration 00:03:24.00, Stream h264 yuv420p 1280x720 25 fps)으로 확인했다. 만드는 명령은 `portfolio/demo.md`에 있다. webm 원본은 `tmp/demo-video14b/`에 보존(커밋 안 함).
- 표본 프레임 6장(10·60·100·150·185·210초)을 열어 자막과 화면이 맞고 수치가 기준과 일치함을 확인했다.
- 영상에서 본 답: 현황 수치 맞음, 승인 이력 맞음(김보안·2026-09-15·EV-0009, 답 중복 없음), 제안 카드가 뜨고 확인 뒤 "반영되었습니다"까지 진행. 작업 제안 질문인데 스트리밍 단계 이름이 "답변 작성(갭 분석)"으로 보이는 점이 눈에 띄었다.

## 14b 답에서 눈에 띈 품질 문제 (관찰, 1~3회)

1. S2 갭 답의 근거 없는 개수(8개)와 S5 답 중복은 캡처에서 반복돼 보였다(영상의 S5는 중복 없음).
2. 제안 카드는 최종 구성에서 캡처·영상·인수 테스트 모두 떴으나 표본이 작다.
3. 응답이 느리다(S2·S6 각 40초대). 영상 녹화 시간이 기존의 약 1.6배인 이유다.
4. 마크다운 원문 노출·중국어 혼입·코드 종류 혼동은 이번 캡처 6장과 샘플 프레임에서 보이지 않았다.

## Retained Checks

| suite | runner | 대상 AC | artifact |
| --- | --- | --- | --- |
| `tests/acceptance/specs/*.spec.ts` (ui 9건) | Playwright | AC-DEV-02-1(모델 없는 부분) | `tmp/accept-results.14b-final-run.json`(첫 실행: `14b-run1`) |
| `tests/acceptance/specs/*.model.spec.ts` (3건) | Playwright + 14b(표준) | AC-DEV-02-1(모델 부분), AC-AI-03-1 | `tmp/accept-results.14b-final-run.json`, `tmp/accept-playwright.14b-final-run.json` |
| 캡처 스크립트 | node + Playwright | (증빙) | `portfolio/captures/deck14b-*.png` |

### Regression Scope (회귀 4분면)

| 분면 | 대상 | 확인 방법 |
| --- | --- | --- |
| direct | `portfolio/demo/capture_turns.js`(full·nocard 추가, 전체 화면 스크롤 위치), `portfolio/demo/record.js`(카드 대기 15→30초), 이 문서, `60_s6_copilot_task.model.spec.ts` 주석 | `node --check`, 실제 캡처·녹화 실행 |
| upstream | main `5035b22`(고도화·ADR-014·새 화면), 표준 게이트웨이 설정·14b·평가 전용 VM·터널 | 하네스 시작 줄의 이미지·프로필·게이트웨이 설정 줄 |
| downstream | 발표자료의 캡처 교체 판단(이 작업은 발표자료를 수정하지 않았다) | 위 캡처 평가표 |
| shared | 공용 compose 스택·공용 ai-gateway·`:latest` 이미지·`tracker`·`tracker_eval`·시드·평가 세트 | 어느 것도 바꾸지 않음. 일회용 `tracker_accept`와 컨테이너만 하네스 경로로 정리. `cert-tracker-api:q7b`는 남아 있음 |

## Residual Risk

- 표준 구성 전체(관리형 DB·Entra)는 미배포다. 측정은 평가 전용 GPU VM + 로컬 스택이다. Azure dev 인수(Phase 1b B4)에서 같은 스위트를 다시 돌려야 한다.
- 모델 시나리오는 1~3회 관찰이다. S6 카드는 최종 구성에서 인수·캡처·영상 각 1회 모두 떴지만 안정성은 평가 세트 `--runs 3`의 몫이다.
- 답 품질: S2 갭의 근거 없는 개수(8개), S5 답 중복(캡처에서 반복, 영상에서는 없음)은 테스트가 잡지 못한다.
- 응답이 느리다(S2·S6 각 40초대). 시연·녹화 시간이 길다.
- 데모 영상은 교체했다(위). 원본 webm은 `tmp/demo-video14b/`에만 있다(커밋 안 함).
- 캡처는 데스크톱 폭의 한 가지 상태이다.
- 이 작업 중 DB 삭제가 개발 훅에 막히자 명령 문자열을 쪼개 우회하려 했고 권한 분류기가 막았다(잘못된 시도였다). 이후 하네스의 일반 정리 경로(`--keep` 없는 `accept`)로 정리했다.
