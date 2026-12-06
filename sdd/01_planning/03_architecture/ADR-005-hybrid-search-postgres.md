# ADR-005: 하이브리드 검색은 PostgreSQL(pgvector + 키워드, RRF)로 한다

- 상태(Status): accepted (2026-11-28, `docs/roadmap.md` R1 "기술 스택 확정"과 R10의 적용 검토를 사후에 ADR 형식으로 옮김)
- 결정자: kowlbear(프로젝트 소유자) · 리뷰어: 이 문서는 PR #30의 spec-reviewer 판정(구현 검토는 M6 PR)
- 관련 AC: AC-AI-07-1, AC-AI-07-2 · 백로그: AI-07 · 관련 요구: `docs/roadmap.md` 4.2·R10, `docs/phase0-kit.md` 1장, `db/schema_search.sql`

## 맥락 (Context)

사용자는 요구사항 코드를 몰라도 "비밀번호", "취약점 테스트" 같은 말로 요구사항을 찾아야 한다(AI-07). 검색 대상은 작다: 공용 DB의 임베딩 적재 수는 요구사항 101건, 증적 11건이다(`docs/progress.md` W4). 카탈로그는 자체 요약만 담고 표준 본문은 없다.

리테일 챗봇 설계(ADR-002)는 BM25 + 벡터 + RRF의 하이브리드 검색에 별도 검색 엔진을 쓴다.

## 결정 (Decision)

별도 검색 서비스 없이 PostgreSQL 안에서 벡터 순위(pgvector, `embed` 별칭 1024차원, HNSW 코사인)와 키워드 순위(pg_trgm)를 RRF(k=60)로 합친다. 화면 검색창과 코파일럿 도구 `search_controls`가 같은 검색 서비스를 쓴다.

## 근거 (Rationale)

- 비례성: 문서 수가 백 건대라 검색 엔진을 따로 둘 규모가 아니다("별도 검색 서비스 없이 시작", `docs/phase0-kit.md` 1장).
- 보안: 증적 임베딩이 업무 데이터와 같은 DB에 있어 같은 행 수준 보안 정책(`evidence_embedding`의 `org_isolation`)이 적용된다. 회사 격리 장치를 검색 서비스에 다시 만들 필요가 없다(ADR-006).
- 운영·비용: 리소스와 배포 대상이 하나 줄어든다.
- 기록 없음: Azure AI Search와의 비용·품질 비교 수치는 저장소에 없다.

## 기각 대안 (Rejected Alternatives)

| 대안 | 기각 사유 | 다시 검토할 조건 |
|---|---|---|
| A. Azure AI Search | Phase 1~2 규모에는 필요 없다. 기각이 아니라 뒤로 미룬 것이다(4.2 표 "선택, Phase 3~4") | 규정 원문 검색이 커질 때 한국어 분석기 하이브리드로 이전 검토(Phase 3) |
| B. 별도 검색 엔진의 BM25(리테일 챗봇 방식 그대로) | 저장소 하나로 단순화했다(R10 "적용(단순화)") | A와 같음 |
| C. 벡터 단독 | INDEX에 기각 대안으로 적혀 있으나 기각 사유와 비교 실험의 기록은 없다 | 기록 없음 |
| D. Graph RAG(Apache AGE) | 보류. 지금은 매핑 테이블로 충분하다(R10) | Phase 2에서 규제·요구사항 매핑이 커질 때 |

## 결과 (Consequences)

- 좋아지는 것: 실제 게이트웨이를 거친 검색에서 '비밀번호' 상위 3건이 CR 1.5·CR 1.7·CR 4.3, '취약점 테스트' 상위 3건이 SVV-3·SVV-2·CR 3.4였다(`./lab.sh verify-gateway`, `docs/progress.md` W4). 임베딩 질의는 모델이 올라간 상태에서 약 62~66ms였다(ADR-008의 CPU 실측).
- 감수하는 것(오늘까지 드러난 것):
  - 키워드 쪽은 형태소 분석이 아니라 trigram이다. 한국어 분석기가 없다.
  - 검색 품질 근거는 질의 두 개의 상위 3건 확인뿐이다. 재현율 같은 검색 전용 평가 세트는 없다.
  - 증적에는 하이브리드 검색 함수가 없다. 코파일럿의 `search_evidence`는 증적 목록의 키워드 검색이다(`docs/progress.md` W4·W6).
  - 증적이 바뀌었을 때 임베딩 갱신은 수동 명령이다(`docs/progress.md` W4).
  - `embed`는 폴백할 수 없어(ADR-001) 임베딩 모델이 내려가 있으면 검색 첫 호출이 느리거나 실패한다. 모델을 바꾸면 임베딩을 전부 다시 만들어야 한다.
- 후속 작업: 증적 파일 본문 검색은 Phase 3(`db/schema_search.sql` 주석), 규정 원문이 커지면 대안 A 재검토.

> 규칙: 결정은 사람이 내린다. Claude는 대안 탐색(plan mode)과 초안을 돕는다. 파일명에 날짜·버전 접미사 금지(Final-Only Rule) — 바뀌면 새 ADR로 supersede.
