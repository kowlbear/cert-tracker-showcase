# Origin & Lineage: <dataset name>

> 위치: `sdd/01_planning/04_data/origin_lineage.md` · AI 기본법 산출물(Origin 기록) · Datasheets for Datasets(Gebru et al., 2021) 축약

## Origin (출처)
- 원천: <시스템/공개 API/문서셋> · 수집 방법·기간: <...>
- 수집 주체·목적: <...>

## License (라이선스·이용 조건)
- <공공누리 유형 / 사내 데이터 이용 승인 / 계약 조건>

## Personal Data (개인정보 처리)
- 포함 PII 유형: <...> · 처리: <마스킹/가명화/삭제> · 검증: <PII 잔존 0건 테스트 링크>

## Lineage (변환 계보)
| 단계 | 입력 | 처리 | 출력 | 코드 |
|---|---|---|---|---|
| raw | <...> | 보존(불변) | <...> | - |
| masked | <...> | PII 마스킹 | <...> | <pipeline/pii.py> |
| labeled | <...> | 라벨링·검증·재시도 | <...> | <pipeline/label.py> |

## Version (버전)
- 현재 버전: v<N> · 등록 위치: <Azure ML data asset / 경로> · 해시: <sha256>

## Known Limitations (한계)
- 대표성·세그먼트 편중·라벨 오류율: <...>
