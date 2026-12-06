# 데모 영상 (포트폴리오 패키지 #7)

규격: 5분 내외, 시나리오 3개 + 실패·통제 장면 1개, 계정 없이 열람 가능한 링크, 키·연결 문자열·개인정보 노출 금지.

| 구간 | 장면 | 보여 줄 것 |
| --- | --- | --- |
| 0:00–0:30 | 문제·사용자 | 요구 1개와 성공지표 |
| 0:30–1:30 | 시나리오 1 | coordinator(router)가 서브에이전트를 고르는 과정 + 단계 이벤트 스트리밍 (S1 현황 브리핑) |
| 1:30–2:30 | 시나리오 2 | 근거 칩이 붙은 답변 — 하이브리드 검색 (S3 요구사항 해설) |
| 2:30–3:30 | 시나리오 3 | 사람 확인 후 반영 (S2 작업 생성 제안 → 확인 카드) |
| 3:30–4:30 | 실패·통제 | 조회 일부 실패 → 부분 결과 + 빠진 범위 주석, 또는 viewer의 제안 차단 |
| 4:30–5:00 | 지표·마무리 | Before/After 1장 + 배포·모니터링 화면 |

영상 링크:

## 녹화본 (2026-12-01, 표준 구성 14b·새 화면)

- 파일: [demo/cert-tracker-demo.mp4](demo/cert-tracker-demo.mp4) — 3분 24초, 1280×720, H.264(yuv420p) 25fps, 약 3.3MB, 화면 아래 자막, 음성 없음
- 녹화 방법: 일회용 인수 환경(`./lab.sh accept --model --keep` — DB `tracker_accept`, api 8012, web 8013)에서 Playwright로 자동 녹화([demo/record.js](demo/record.js)). 공용 DB에는 쓰지 않는다. 화면의 데이터는 모두 가상 시드다. 코파일럿 답은 실제 모델(표준 구성 chat-large = qwen2.5:14b, Azure GPU VM의 Ollama) 답 그대로이고, 자막에는 "자체 호스팅 모델"로만 적는다.

| 구간 | 장면 | 비고 |
| --- | --- | --- |
| 0:00–0:26 | 업무 화면: 대시보드 → 목표(SL 갭 매트릭스) → 요구사항 상세 → 자연어 검색 | |
| 0:26–1:03 | 증적 업로드 → 요구사항 3개 연결 → 제출 → 본인 승인 거부 → 다른 사람 승인 → 감사 로그 체인 검증 | |
| 1:03–2:35 | 코파일럿 시나리오 3개: 현황 브리핑(근거 칩 이동), 갭 분석, 승인 이력 | 14b 답은 실행마다 조금 다르다 |
| 2:35–2:50 | 통제 장면: 타사 데이터 질문, 인증 보장 요청을 코드가 거절 | 모델 미호출 |
| 2:50–3:24 | 제안 → 사람 확인: 확인 카드 → 확인 → 작업 생성 | 자체 호스팅 모델이 제안 도구를 불러 카드가 떴다 |

구간 원본(webm): a 26.3초, b 37.0초, c 91.4초, d 15.7초, e 33.6초(합계 204초).

### mp4 만드는 방법 (다시 만들 때)

호스트에 ffmpeg가 없다. Playwright 번들 ffmpeg는 VP8만 되므로 Docker 공개 이미지 `mwader/static-ffmpeg:7.0`(ffmpeg만 들어 있고 ffprobe는 없다)을 쓴다. Git Bash에서는 `MSYS_NO_PATHCONV=1`과 `pwd -W`(Windows 경로)가 필요하다.

```bash
# 1) 녹화(인수 스택이 떠 있어야 한다: ./lab.sh accept --model --keep)
DEMO_OUT="$PWD/tmp/demo-video14b/" node portfolio/demo/record.js a,b,c,d,e
# 2) 이어 붙이기·변환 (구간 순서대로, 무음, 1280x720, H.264 yuv420p)
export MSYS_NO_PATHCONV=1; W=$(cd tmp/demo-video14b && pwd -W)
docker run --rm -v "$W:/w" mwader/static-ffmpeg:7.0 -hide_banner -loglevel error -y   -i /w/a-tracker.webm -i /w/b-evidence.webm -i /w/c-copilot.webm -i /w/d-guardrail.webm -i /w/e-proposal.webm   -filter_complex "[0:v]fps=25,scale=1280:720,setsar=1[v0];[1:v]fps=25,scale=1280:720,setsar=1[v1];[2:v]fps=25,scale=1280:720,setsar=1[v2];[3:v]fps=25,scale=1280:720,setsar=1[v3];[4:v]fps=25,scale=1280:720,setsar=1[v4];[v0][v1][v2][v3][v4]concat=n=5:v=1:a=0[v]"   -map "[v]" -an -c:v libx264 -pix_fmt yuv420p -crf 28 -preset medium -movflags +faststart /w/cert-tracker-demo.mp4
# 3) 확인: docker run --rm -v "$W:/w" mwader/static-ffmpeg:7.0 -hide_banner -i /w/cert-tracker-demo.mp4  (Duration·Stream 줄)
```

### 영상에서 본 점

- 자막과 화면이 맞는다(표본 프레임 6장 확인). 수치 20.8%·42, 38.3%·29는 대시보드와 일치.
- 제안 구간 스트리밍 중 단계 표시가 "답변 작성(갭 분석)"으로 나온다(작업 제안 질문인데 단계 이름은 갭 분석). 카드와 "반영되었습니다"는 정상.
- 시나리오 ① 스트리밍 도중 마크다운 기호가 잠깐 보이는 경우가 있다(이전 녹화에서 관찰).
- 카드의 만료 표시는 시스템 시계(2026. 12. 2.)이고 시드 기준일(2026-12-10)과 다르다.

아직 없는 것: 음성 설명, 5분 규격(문제·사용자 도입부, Before/After·배포 화면 마무리), 계정 없이 열람 가능한 공개 링크.
