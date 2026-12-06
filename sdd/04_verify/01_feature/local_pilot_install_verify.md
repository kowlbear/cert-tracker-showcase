# Verify: 파일럿 사내 설치판 — 개발 PC 설치 리허설 (ADR-015)

> 위치: `sdd/04_verify/01_feature/local_pilot_install_verify.md` · current-state overwrite · 원본 출력은 작업자 터미널(커밋 안 함), 스크린숏은 `portfolio/captures/local-pilot-*.png`
> 검증일: 2026-12-01 · 브랜치 `feat/local-pilot-install`(시작 HEAD `65feaef`)
> 한계: **대상 노트북(i7-1360P)에서 돌린 것이 아니다.** 개발 PC에서 `deploy/local/` README 순서대로 한 리허설이다. 성능 수치는 이 PC의 것이다.

## Status

- 결과: README 순서(bench → install → start → 접속 점검 → smoke → 화면 → stop/start → down)가 **끝까지 돌았다**. 막힌 곳은 `.env` 경로를 바꿀 수 없던 것 하나였고 고쳤다(아래 "고친 것").
- 기준 수치 훼손 없음: 리허설 DB에서 `T-IS2000-SL2 20.8%·갭 42`, `T-SDLA 38.3%·갭 29` 그대로(시드·평가 세트는 건드리지 않았다).
- 코파일럿 답의 내용 품질은 3b 수준이다(아래 Residual Risk). 이 문서는 "설치판이 돈다"까지만 판정한다.

## 환경

| 항목 | 값 |
| --- | --- |
| PC | AMD Ryzen 7 5800H(8코어·16스레드), RAM 13.9GB, 시작 때 여유 약 4.4GB, GPU(RTX 3060 Laptop)는 `num_gpu=0`으로 쓰지 않음 |
| Docker | 서버 29.9.3, WSL 가상 머신 메모리 상한 약 2.5GB(`docker info`의 MemTotal 2520653824) |
| 호스트 Ollama | `qwen2.5:3b`, `bge-m3`(미리 받아 둠, `-PullModels` 안 씀) |
| 설치판 | `deploy/local/compose.yml`(프로젝트 `cert-tracker-pilot`), 게이트웨이 `litellm.cpu.yaml` |
| `.env` | 메인 체크아웃의 파일을 **경로로만** 넘김(`-EnvFile`, `--env-file`). 내용은 읽지 않았고 워크트리에 복사하지 않았다 |
| 개발 스택 | `cert-tracker-*` 중지 상태 그대로(켜지도 지우지도 않음) |
| 이미지 빌드 | 캐시가 있는 상태라 26초. 처음부터의 빌드 시간은 못 쟀다 |

## 단계별 결과

| # | 단계 | 명령 | 결과 |
| --- | --- | --- | --- |
| 1 | bench(CPU, 기본값) | `powershell -ExecutionPolicy Bypass -File deploy\local\bench.ps1` | 100% CPU / 0% GPU(size_vram 0MB). 프롬프트 2692토큰 122.9·120.0 tok/s(평균 121.5), 생성 400토큰 12.66·12.82 tok/s(평균 12.74), 1회 총 53.5·53.7초, 임베딩 1건 0.05초(첫 호출 2.12초). 한 턴 예상 재작성 0회 59초·1회 115초, 판정 "느리지만 가능"(B 구간). 결과 파일 `deploy/local/bench-result.txt`는 커밋하지 않음(`.gitignore`에 추가) |
| 2a | install(`.env` 없음 분기) | `install.ps1 -EnvFile C:\Users\ms\.claude\jobs\9360b15c\tmp\envtest.env` | 사전 점검 통과 → ".env가 없어 .env.example을 복사했습니다" → exit 0, 임시 경로에 파일 생성. 저장소 복사 없이 확인 |
| 2b | install(`.env` 있음) → 빌드 | `install.ps1 -EnvFile <메인 .env 경로>` | exit 0, 26.0초. 이미지 `cert-tracker-pilot-api`(456MB)·`-web`(74.5MB)·`-migrate`(537MB). 공용 `cert-tracker-*:latest` 태그는 건드리지 않음 |
| 3 | start | `start.ps1 -EnvFile <경로>` | exit 0, "준비됨: http://127.0.0.1:8080"까지 **16.7초**(두 번째 시작은 15.2초). migrate 로그: `0001`→`0002`→`0003` 리비전, `seed: demo loaded`, `seed: pilot loaded`, `seed: litellm database created`(migrate 2.2초). embed-ingest: 게이트웨이 기동 전이라 **재시도 2회** 뒤 성공, 종료 코드 0, 약 37초(`StartedAt`~`FinishedAt`). 적재 `control: 대상 101건, 임베딩·upsert 101건`, `evidence[…f001]: 대상 12건, 임베딩·upsert 12건`. DB `control_embedding` 101행·`evidence_embedding` 12행 |
| 4 | 포트 노출 | `docker ps --filter name=cert-tracker-pilot`, `Test-NetConnection 127.0.0.1 -Port N` | 호스트 포트는 `127.0.0.1:8080->80/tcp`(web) 하나뿐. db 5432·게이트웨이 4000·api 8000·blob 10000·mail 1025/8025는 `docker ps`에 `5432/tcp`처럼 컨테이너 쪽만 표시되고 호스트 연결은 모두 False. `Get-NetTCPConnection -State Listen`에서 8080만 `127.0.0.1`로 확인(개발 스택이 중지 상태라 포트 충돌 가능성은 따로 검증하지 않음) |
| 5a | smoke(기본 상한) | `smoke.ps1 -EnvFile <경로>` | 화면 200·API 200, 로그인 `pilot-admin@pilot.example` 역할 admin. 대시보드 `P-SWITCH-SL2 17.0% 갭 44 (9/53)`, `P-SDLA 25.5% 갭 35 (12/47)`. 코파일럿 첫 이벤트 0.4초, **완료 42.4초, 종료 상태 정상**, 점검 결과 정상, exit 0. 기본 상한(스트림 90초)에서 시간 초과가 없어 권고값 없이 통과 |
| 5b | DB 뷰 대조 | `docker exec cert-tracker-pilot-db-1 psql -U migrator -d tracker -c "select target_code, progress_pct, gap_count from v_target_progress order by 1"` | `P-SWITCH-SL2 17.0/44`, `P-SDLA 25.5/35`, `T-IS2000-SL2 20.8/42`, `T-OTHER 0.0/54`, `T-SDLA 38.3/29`. 대시보드의 파일럿 회사 두 목표와 일치(나머지 세 목표는 다른 회사, 기준 수치 그대로) |
| 5c | `ollama ps` | `ollama ps` | `qwen2.5:3b 2.2GB 100% CPU 컨텍스트 4096`, `bge-m3 1.2GB 100% CPU`(게이트웨이 경유) |
| 5d | 권고값(B 구간)을 셸 변수로 | 셸에 `COPILOT_STREAM_TIMEOUT_S=150 AI_GATEWAY_TIMEOUT_S=300 COPILOT_MAX_REVISIONS=1 COPILOT_REVISION_WINDOW_S=83 AI_EMBED_TIMEOUT_S=120`을 두고 `docker compose … up -d api` 후 `smoke.ps1 -Question "이번 달 기한이 임박한 요구사항 갭을 알려 줘"` | 컨테이너 안 `printenv`로 다섯 값 모두 반영 확인(compose가 셸 환경에서 받는다. `.env`에 쓰지 않음). 완료 70.1초, 종료 상태 정상(질문이 달라 5a와 직접 비교는 안 됨). 5a는 시간 초과가 없었으므로 이 실행은 "받는지"의 확인이다 |
| 6 | 화면(Playwright, 메인 체크아웃의 `tests/acceptance/node_modules/playwright`, 임시 스크립트) | 1440×1000, 로그인 후 질문 1건 | 로그인 화면과 대시보드 둘 다 "목업 데이터 · 데모 전용 · 실제 자료를 입력하지 마세요" 띠 표시(`.demo-notice` 텍스트 확인). 코파일럿 답변 1건 완료(화면 쪽 소요 초는 출력이 잘려 기록하지 못함). 스크린숏 `local-pilot-login.png`(32162바이트), `local-pilot-dashboard-copilot.png`(138689바이트) — 직접 열어 확인 |
| 7 | stop → start | `stop.ps1 -EnvFile <경로>` → `start.ps1 -EnvFile <경로>` | stop 뒤 `cert-tracker-pilot` 컨테이너 0개, 재시작 15.2초. 전후 `v_target_progress` 5행 동일(`P-SWITCH-SL2:17.0/44,P-SDLA:25.5/35,T-IS2000-SL2:20.8/42,T-OTHER:0.0/54,T-SDLA:38.3/29`). 재시작의 embed-ingest: `임베딩·upsert 0건, 변경 없음 건너뜀 101건 / 12건`, 종료 코드 0, DB 101·12행 유지 |
| 8 | 정리 | `docker compose -p cert-tracker-pilot -f deploy/local/compose.yml --env-file <경로> down -v`, `ollama stop qwen2.5:3b`, `ollama stop bge-m3` | 컨테이너·볼륨 `cert-tracker-pilot_pgdata`·`_blobdata`·네트워크 삭제(훅이 막지 않음). `ollama ps` 빈 목록. 개발 스택 컨테이너는 Exited 상태 그대로. 정리 뒤 여유 메모리 약 4.4GB |

## 측정값 요약

| 항목 | 값 | 출처 |
| --- | --- | --- |
| 프롬프트 처리 | 121.5 tok/s | bench 2회 평균 |
| 생성 | 12.74 tok/s | 같음 |
| 한 턴 예상(재작성 0/1회) | 59초 / 115초 | bench 출력 |
| 첫 기동~접속 가능 | 16.7초(캐시된 이미지·적재된 모델) | `start.ps1` |
| 임베딩 적재 | 약 37초, 재시도 2회, 종료 코드 0 | 컨테이너 `StartedAt`/`FinishedAt`과 로그 |
| 코파일럿 한 턴(smoke 기본 상한) | 첫 이벤트 0.4초, 완료 42.4초, 정상 | `smoke.ps1` |
| 코파일럿 한 턴(B 구간 변수) | 완료 70.1초, 정상(다른 질문) | `smoke.ps1 -Question …` |

CPU_TUNING.md의 개발 PC 참고 실측(프롬프트 116.4, 생성 11.82, 한 턴 예상 63초)과 같은 범위다. 대상 노트북은 생성이 7.1 tok/s로 알려져 있어 이 PC보다 2배가량 느릴 것이다(예전 실측, 재지 않음).

## 고친 것

1. **`.env` 경로 고정(막는 결함)**: compose의 `env_file: ../../.env`가 고정이라 저장소 밖의 `.env`로 리허설할 수 없었다. `${PILOT_ENV_FILE:-../../.env}`로 바꾸고, `install/start/stop/smoke.ps1`에 `-EnvFile` 매개변수(없으면 환경 변수 `PILOT_ENV_FILE`, 없으면 저장소 루트 `.env`)를 달아 `--env-file`과 환경 변수를 같은 경로로 맞췄다. 기본 동작은 그대로다. 스크립트는 여전히 `.env`를 읽지 않는다(`Test-Path`만). 한국어가 든 경로에서도 동작했다.
2. **README 띠 문구**: "실제 자료 입력 금지"를 화면의 실제 문구 "목업 데이터 · 데모 전용 · 실제 자료를 입력하지 마세요"로 맞추고 로그인 화면에도 보인다고 적었다. `-EnvFile` 사용법을 준비물에 한 줄 추가.
3. **`CPU_TUNING.md`**: "`bench-result.txt`는 `.gitignore`에 걸리지 않는다"를 `.gitignore`에 넣었으므로 문장을 맞췄다. `.gitignore`에 `deploy/local/bench-result.txt` 한 줄 추가.

작업 중 내 편집 실수로 `-EnvFile` 매개변수 기본값 따옴표가 깨진 적이 있었고(파서 오류) 같은 작업 안에서 바로 고쳤다.

## Retained Checks

| suite | runner | 대상 | artifact |
| --- | --- | --- | --- |
| 설치 리허설 수동 단계(위 표 1~8) | PowerShell 5.1 스크립트, docker compose | ADR-015 결정 1~6 | 이 문서, 작업자 터미널 출력 |
| 화면 띠·답변 캡처 | Playwright(임시 스크립트, 커밋 안 함) | ADR-015 결정 6 | `portfolio/captures/local-pilot-login.png`, `local-pilot-dashboard-copilot.png` |
| 기존 화면 테스트 `web/src/components/DemoNotice.test.tsx` | vitest | 띠 문구 | 이번에 다시 돌리지 않음 |

### Regression Scope (회귀 4분면)

| 분면 | 대상 | 확인 방법 |
| --- | --- | --- |
| direct | `deploy/local/compose.yml`, `install/start/stop/smoke.ps1`, README, CPU_TUNING.md, `.gitignore` | 위 리허설 전 단계 실행 |
| upstream | 스키마·마이그레이션·시드(`db/*`, `api/migrations`), 게이트웨이 `litellm.cpu.yaml`, 호스트 Ollama, 코파일럿 그래프 | migrate 로그, embed-ingest 로그, smoke, `v_target_progress` 대조. 파일은 수정하지 않음 |
| downstream | 대상 노트북 설치 안내를 받는 사람, 발표·포트폴리오 문서 | 수정하지 않음. 이 문서가 ADR-015 "확인할 것"의 개발 PC 쪽 값을 제공한다(ADR에는 아직 적지 않음) |
| shared | 개발 compose 스택(`cert-tracker-*`), `:latest` 공용 이미지, `tracker` DB, 시드·평가 세트 | 어느 것도 바꾸지 않음. 설치판은 `cert-tracker-pilot-*` 이름·볼륨만 만들고 `down -v`로 지웠다 |

## Residual Risk

- **대상 노트북 실측 없음.** i7-1360P의 속도(예전 프롬프트 36·생성 7.1 tok/s)에서는 한 턴이 C 구간(75~200초)일 가능성이 크고, 그때는 CPU_TUNING.md의 C 값(스트림 240초, 재작성 0)이 필요하다. 이 PC에서는 기본 상한으로 통과했으므로 C 구간 동작은 검증하지 못했다.
- 이미지를 처음부터 빌드하는 시간, 이미지·베이스 레이어를 처음 받는 시간은 못 쟀다(캐시 있음). README의 "첫 기동은 몇 분"이 맞는지는 대상 노트북에서 봐야 한다. 이 PC의 첫 기동은 17초(접속 가능)+임베딩 약 37초였다.
- Docker 메모리 상한이 약 2.5GB(WSL)인 상태에서 돌았다. 권장 16GB 이상 노트북과 조건이 다르다.
- **코파일럿 답의 사실 오류**: 화면 캡처의 답은 "이 목표들은 모두 진척률이 0%"라고 썼으나 대시보드는 17%·25.5%다(답에 "(확인 필요)" 주석이 붙었다). smoke 5a의 답도 요구사항 목록·기한 서술이 맞지 않았다. 3b 모델의 품질 한계(ADR-015 결과 절)로 보이며 `api/`·`agent/`의 결함인지는 이 작업 범위에서 가리지 못했다. 시연에서는 숫자를 대시보드로 보여 주고 코파일럿 답은 준비한 질문으로 먼저 확인해야 한다.
- embed-ingest는 첫 기동에서 게이트웨이가 뜨기 전에 2회 실패 후 성공한다(트레이스백이 로그에 남는다). 기능 문제는 아니나 로그를 보는 사람이 놀랄 수 있다. compose의 `ai-gateway`에 헬스체크가 없고 api는 `service_started`만 기다린다.
- `start.ps1`의 "준비됨"은 web/API 응답만 본다. 임베딩 적재가 끝나기 전(약 37초)에 smoke를 돌리면 검색 도구가 비어 있을 수 있다(이번에는 smoke가 적재 완료 뒤였다).
- 접근 차단은 호스트에서의 연결 실패로만 확인했다. 같은 LAN의 다른 기기에서의 접속은 시험하지 않았다(`127.0.0.1` 바인딩과 `Listen` 목록으로 갈음).
- 제안 도구·viewer 권한 등 기존 테스트가 다루는 부분은 이번에 다시 돌리지 않았다.
