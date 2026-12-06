-- =====================================================================
-- 검색 확장 (Phase 1): 요구사항·증적 하이브리드 검색 = 벡터(bge-m3, 1024) + 키워드, RRF 결합
-- 리테일 챗봇 ADR-002(Hybrid RAG) 패턴을 저장소 하나(PostgreSQL)로 단순화했다.
-- 필요: pgvector (로컬 이미지 pgvector/pgvector:pg16, Azure Flexible Server는 vector 확장 허용 목록 등록)
-- 임베딩 값은 적재 작업(seed-ingest)이 AI 게이트웨이의 embed 별칭으로 채운다. 파생 데이터라 언제든 재생성.
-- =====================================================================
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE control_embedding (
    control_id  uuid PRIMARY KEY REFERENCES control(id) ON DELETE CASCADE,
    model       text NOT NULL DEFAULT 'embed',      -- 별칭. 모델 교체 시 전량 재생성
    content     text NOT NULL,                      -- code + title_ko + summary_ko + evidence_guide_ko
    embedding   vector(1024) NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX control_embedding_hnsw ON control_embedding USING hnsw (embedding vector_cosine_ops);
CREATE INDEX control_trgm ON control USING gin ((code || ' ' || title_ko || ' ' || coalesce(summary_ko,'')) gin_trgm_ops);

CREATE TABLE evidence_embedding (
    evidence_id     uuid PRIMARY KEY REFERENCES evidence(id) ON DELETE CASCADE,
    organization_id uuid NOT NULL REFERENCES organization(id),
    model           text NOT NULL DEFAULT 'embed',
    content         text NOT NULL,                  -- title + type + description (파일 본문은 Phase 3)
    embedding       vector(1024) NOT NULL,
    updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX evidence_embedding_hnsw ON evidence_embedding USING hnsw (embedding vector_cosine_ops);
CREATE INDEX evidence_trgm ON evidence USING gin ((title || ' ' || coalesce(description,'')) gin_trgm_ops);

ALTER TABLE evidence_embedding ENABLE ROW LEVEL SECURITY;
CREATE POLICY org_isolation ON evidence_embedding
    USING (organization_id = current_setting('app.current_org', true)::uuid)
    WITH CHECK (organization_id = current_setting('app.current_org', true)::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON control_embedding, evidence_embedding TO app_user;

-- 하이브리드 검색: 벡터 순위 + 키워드(trigram) 순위를 RRF(k=60)로 결합
CREATE FUNCTION search_controls(p_query text, p_query_vec vector(1024), p_limit int DEFAULT 10)
RETURNS TABLE (control_id uuid, code text, title_ko text, score double precision, vector_rank int, keyword_rank int)
LANGUAGE sql STABLE AS $$
    WITH v AS (
        SELECT e.control_id, row_number() OVER (ORDER BY e.embedding <=> p_query_vec) AS r
          FROM control_embedding e ORDER BY e.embedding <=> p_query_vec LIMIT 50),
    k AS (
        SELECT c.id AS control_id,
               row_number() OVER (ORDER BY word_similarity(p_query, c.code || ' ' || c.title_ko || ' ' || coalesce(c.summary_ko,'')) DESC) AS r
          FROM control c
         WHERE p_query <% (c.code || ' ' || c.title_ko || ' ' || coalesce(c.summary_ko,''))   -- 단어 단위 유사도(짧은 한국어 질의에 적합)
            OR c.code ILIKE '%' || p_query || '%'
         LIMIT 50)
    SELECT c.id, c.code, c.title_ko,
           coalesce(1.0/(60+v.r),0) + coalesce(1.0/(60+k.r),0) AS score,
           v.r::int, k.r::int
      FROM control c
      LEFT JOIN v ON v.control_id = c.id
      LEFT JOIN k ON k.control_id = c.id
     WHERE v.r IS NOT NULL OR k.r IS NOT NULL
     ORDER BY score DESC
     LIMIT p_limit;
$$;
