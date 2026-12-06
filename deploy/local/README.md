# 파일럿 회사 사내 설치판

한 대의 Windows 노트북에서 인증 트래커와 코파일럿을 목업 데이터로 시연하는 설치판이다(결정: `sdd/01_planning/03_architecture/ADR-015-local-pilot-install.md`). 접속은 그 노트북 안에서만 한다.

## 준비물

- Windows 10/11, Windows PowerShell 5.1
- Docker Desktop (실행 중일 것). 이 저장소를 받아 그 노트북에서 직접 빌드한다.
- 호스트에 설치한 Ollama (`ollama` 명령). 모델은 컨테이너가 아니라 호스트의 Ollama가 돌린다(GPU 없이 CPU).
- 권장 메모리 16GB 이상(Docker Desktop과 Ollama가 함께 쓴다). 디스크는 이미지와 모델용으로 20GB 이상 여유.
- 저장소 루트의 `.env` (아래 순서 4). 값은 사람이 직접 채우며 저장소에 올리지 않는다. 다른 위치의 파일을 쓰려면 모든 스크립트에 `-EnvFile <절대경로>`(또는 셸 환경 변수 `PILOT_ENV_FILE`)를 주고, compose를 직접 부를 때는 `PILOT_ENV_FILE=<절대경로>`와 `--env-file <절대경로>`를 함께 준다.

## 순서

모든 명령은 저장소 루트에서 실행한다.

1. **받기**: GitHub에서 저장소를 받는다(`git clone`).
2. **bench**: `deploy\local\bench.ps1`로 이 노트북의 Ollama 속도를 먼저 잰다(전체 설치 전). 결과 해석과 권고는 `deploy\local\CPU_TUNING.md`.
3. **install**: `powershell -ExecutionPolicy Bypass -File deploy\local\install.ps1`
   점검(docker·compose·ollama, 메모리·디스크) 후 `.env`가 없으면 `.env.example`을 복사하고 끝낸다. 모델을 자동으로 받으려면 `-PullModels`를 붙인다. 받을 모델 목록은 `deploy\local\litellm.cpu.yaml`의 `model:` 줄이다.
4. **`.env` 채우기**: 복사된 `.env`에서 `.env.example`의 안내대로 값을 채운다(게이트웨이 키 등). 이 스크립트들은 `.env`를 읽지 않는다. 채운 뒤 `install.ps1`을 다시 실행하면 이미지 빌드까지 진행한다.
5. **start**: `powershell -ExecutionPolicy Bypass -File deploy\local\start.ps1`
   준비될 때까지 기다린 뒤 접속 주소(기본 `http://127.0.0.1:8080`, `.env`의 `PILOT_WEB_PORT`로 변경)를 출력한다. 첫 기동은 시드와 임베딩 적재 때문에 몇 분 걸린다. 적재 진행: `docker compose -f deploy\local\compose.yml --env-file .env logs embed-ingest`.
6. **smoke**: `powershell -ExecutionPolicy Bypass -File deploy\local\smoke.ps1`
   상태 확인, 로그인, 대시보드 진척, 코파일럿 질문 1건의 첫 이벤트·완료까지 걸린 초와 종료 상태(정상/시간 초과)를 출력한다. `-Question "..."`으로 질문을 바꾼다. 소요 시간은 `CPU_TUNING.md`의 기록 양식에 적어 둔다.
7. **시연**: 브라우저에서 접속 주소를 연다. 화면 위쪽에 "목업 데이터 · 데모 전용 · 실제 자료를 입력하지 마세요" 띠(로그인 화면에도 보인다)가 보인다. CPU에서는 코파일럿 한 턴이 1~2분 걸릴 수 있으니 준비한 질문 위주로 보여 준다.
8. **stop**: `powershell -ExecutionPolicy Bypass -File deploy\local\stop.ps1` (컨테이너만 멈추고 데이터는 유지)

## 시연용 계정

개발 로그인(이메일만 입력)이다. 파일럿 시드의 자리표시 구성원이며 실제 사람 정보가 아니다.

**주의**: 이 로그인에는 비밀번호가 없어 그 PC를 쓰는 누구나 어떤 역할로든 들어갈 수 있다. 화면은 `127.0.0.1`에만 열려 다른 기기에서는 접속되지 않는다. 자리를 비울 때는 PC를 잠그고, 실제 자료는 넣지 않는다(목업 데이터 · 데모 전용).

| 이메일 | 표시 이름 | 역할 |
| --- | --- | --- |
| `pilot-admin@pilot.example` | 파일럿 관리자 | admin |
| `pilot-fw@pilot.example` | 펌웨어 담당 | editor |
| `pilot-qa@pilot.example` | 검증 담당 | editor |
| `pilot-pm@pilot.example` | 인증 PM | editor |
| `pilot-viewer@pilot.example` | 경영 열람 | viewer |

초대 메일은 설치판 안의 메일 수신기로만 가고 밖으로 나가지 않는다(호스트 포트 없음).

## 목업 데이터 주의

`db/pilot_seed.sql` 머리말의 주의를 그대로 따른다.

- 제품의 기능 범주만 시판 산업용 이더넷 L2 스위치의 일반 사양을 참고했다.
- 진척·담당·증적·승인·제외 기록은 모두 가상이며 실제 제품·제조사의 IEC 62443 인증 상태·문서와 무관하다.
- 파일럿 회사 밖의 화면·발표에는 이 데이터를 실제 인증 현황처럼 보여 주지 않는다.
- 실제 인증 자료를 이 설치판에 넣지 않는다.

## 모델 라이선스

`qwen2.5:3b`는 Qwen Research License(비상업)다. 목업 시연과 의견 수렴까지만 쓰고 실제 도입 전에 교체한다(ADR-015). `bge-m3`는 MIT.

## 구성

- compose 프로젝트 이름 `cert-tracker-pilot`, 볼륨 `pgdata`·`blobdata`는 개발용 스택과 따로다. 같은 PC에서 개발 스택과 동시에 떠도 충돌하지 않는다.
- 호스트에 여는 포트는 web 하나(`127.0.0.1:${PILOT_WEB_PORT:-8080}`). web이 `/api`를 api로 프록시한다. db·게이트웨이·api·blob·mail은 호스트 포트가 없다.
- CPU용 시간 상한 등은 compose 변수로 바꾼다: `AI_GATEWAY_TIMEOUT_S`, `COPILOT_STREAM_TIMEOUT_S`, `COPILOT_REVISION_WINDOW_S`, `COPILOT_MAX_REVISIONS`, `COPILOT_PROMPT_TOKEN_BUDGET`, `COPILOT_MAX_OUTPUT_TOKENS`. `.env`나 셸에 넣으면 적용된다. 권고 값은 `CPU_TUNING.md`.
- 데이터 통합 의견 수렴 자료: `deploy\local\docs\data_integration_questionnaire.md`, CSV 양식 `deploy\local\docs\import_templates\`(가져오기 기능은 아직 없다).

## 문제 해결

| 증상 | 확인 |
| --- | --- |
| `install.ps1`이 Docker가 없다고 함 | Docker Desktop을 실행하고 완전히 뜬 뒤 다시 실행 |
| `start.ps1`이 시간 초과 | `docker compose -f deploy\local\compose.yml --env-file .env ps`, `logs migrate api` 로 어느 서비스가 멈췄는지 확인 |
| 코파일럿이 오류·시간 초과 | `ollama list`로 모델이 받아졌는지, 호스트에서 `ollama ps`로 모델이 올라오는지 확인. 첫 질문은 모델 적재로 더 걸린다. 상한은 `CPU_TUNING.md` |
| 컨테이너에서 Ollama에 닿지 않음 | Ollama가 실행 중인지 확인. 게이트웨이는 `host.docker.internal:11434`로 접속한다 |
| 검색·증적 질문이 비어 있음 | `logs embed-ingest`에서 적재가 끝났는지 확인(재시도 중일 수 있음). 다시 돌리기: `docker compose -f deploy\local\compose.yml --env-file .env up embed-ingest` |
| 첫 기동 때 `embed-ingest` 로그에 재시도·트레이스백이 두 번쯤 남음 | 정상이다. 임베딩 적재가 게이트웨이·Ollama보다 먼저 떠서 재시도하는 것이며 끝나면 `exit 0`으로 마친다 |
| 포트 8080이 사용 중 | `.env`에 `PILOT_WEB_PORT=<다른 번호>` 후 `start.ps1` |
| 변경한 설정이 반영 안 됨 | `start.ps1`을 다시 실행(`up -d`가 바뀐 서비스를 다시 만든다) |

## 데이터까지 지우기 (스크립트 없음, 직접 실행)

데이터베이스·증적 파일이 모두 사라진다. 다음 `start.ps1`에서 시드부터 다시 적재된다.

```powershell
docker compose -f deploy\local\compose.yml --env-file .env down -v
```
