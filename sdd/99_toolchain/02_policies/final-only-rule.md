# Policy: Final-Only / Placement / Evidence Sidecar

- **Placement Rule**: 정본은 `sdd/` 한 곳. `docs/`·위키 사본 금지. 데이터=`04_data`, API=`05_api`, 화면=`02_screen`.
- **Final-Only Rule**: `*_v2.md`, `*_20260101.md` 같은 날짜·버전 사본 금지. current-state overwrite, 히스토리는 git.
- **Evidence Sidecar**: 요약(durable summary)은 고정 경로에 덮어쓰고(`tmp/proof-results.json`), 원본 증거는 타임스탬프 폴더에 누적(`tmp/proof-runs/<UTC>.json`).
- **INDEX.md**: 각 폴더 1단 진입점. 새 문서 = INDEX 한 줄 + 본문.
- **03_build**는 실행 로그가 아니라 지금의 구현 상태: Absorbed Planning → entry → router → leaf → modules → behavior.
