"""요구사항 하이브리드 검색 (AC-AI-07-1, AC-AI-07-2).

화면 검색창(GET /api/v1/catalog/search)과 코파일럿 search_controls 도구(M7)가 이 함수를 같이 쓴다.
- 질의를 embed 별칭으로 임베딩하고, db/schema_search.sql 의 SQL 함수 search_controls()
  (벡터 + trigram 키워드, RRF k=60)를 그대로 부른다. 검색 SQL을 새로 만들지 않는다.
- 반환 필드는 agent/tools.json search_controls.returns 를 채운다:
  {control_code, catalog, title_ko, score, vector_rank?, keyword_rank?} (+ control_id).
- 카탈로그는 RLS가 없는 공용 데이터다. 호출자는 회사 트랜잭션(org_session) 안에서 부른다.

증적 검색(search_evidence)은 schema_search.sql 에 SQL 함수가 없어 여기 두지 않는다(M7에서 결정:
도구는 evidence_service.list_evidence 의 키워드 검색을 쓴다).
코파일럿 도구는 embed_query()로 DB 세션을 열기 전에 임베딩하고
search_controls_by_vector()로 조회한다(연결을 잡은 채 모델을 기다리지 않는다).
search_controls()는 두 단계를 차례로 부르는 기존 진입점이다.
"""

from __future__ import annotations

from typing import Any, Final
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.copilot.gateway import EMBED_DIM, Embedder
from app.db.models import Control, ControlCatalog

MAX_QUERY_LEN: Final = 200
MAX_LIMIT: Final = 20
# 카탈로그로 거를 때 SQL 함수에서 넉넉히 받아 거른다(함수에 카탈로그 인자가 없다).
_CATALOG_FETCH: Final = 50


class InvalidQuery(ValueError):
    """빈 질의·너무 긴 질의·잘못된 limit."""


def vector_literal(vec: list[float]) -> str:
    """pgvector 텍스트 표현 '[x,y,...]'. 바인드 파라미터로 넘기고 SQL에서 ::vector 로 바꾼다."""
    if len(vec) != EMBED_DIM:
        raise ValueError(f"벡터 차원이 {EMBED_DIM}이 아님: {len(vec)}")
    return "[" + ",".join(repr(float(x)) for x in vec) + "]"


def normalize_query(query: str) -> str:
    q = " ".join((query or "").split())
    if not q:
        raise InvalidQuery("검색어가 비어 있습니다")
    if len(q) > MAX_QUERY_LEN:
        raise InvalidQuery(f"검색어는 {MAX_QUERY_LEN}자 이하여야 합니다")
    return q


def _check_limit(limit: int) -> None:
    if not 1 <= limit <= MAX_LIMIT:
        raise InvalidQuery(f"limit은 1~{MAX_LIMIT}이어야 합니다")


def embed_query(query: str, *, embed: Embedder) -> tuple[str, list[float]]:
    """질의를 정리해 한 번 임베딩한다. DB 세션 없이 부른다(도구는 세션을 열기 전에 부른다)."""
    q = normalize_query(query)
    [vec] = embed([q])
    return q, vec


def search_controls(
    session: Session,
    query: str,
    *,
    embed: Embedder,
    limit: int = 10,
    catalog: str | None = None,
) -> list[dict[str, Any]]:
    """요구사항 하이브리드 검색. embed 실패(GatewayError)는 호출자에게 그대로 올린다."""
    normalize_query(query)
    _check_limit(limit)
    q, vec = embed_query(query, embed=embed)
    return search_controls_by_vector(session, q, vec, limit=limit, catalog=catalog)


def search_controls_by_vector(
    session: Session,
    query: str,
    vector: list[float],
    *,
    limit: int = 10,
    catalog: str | None = None,
) -> list[dict[str, Any]]:
    """이미 임베딩한 질의로 검색한다(같은 SQL 함수, 같은 반환). 임베딩 호출은 하지 않는다."""
    q = normalize_query(query)
    _check_limit(limit)
    vec = vector
    fetch = _CATALOG_FETCH if catalog else limit
    rows = session.execute(
        text(
            "SELECT control_id, code, title_ko, score, vector_rank, keyword_rank "
            "FROM search_controls(:q, CAST(:v AS vector), :n)"
        ),
        {"q": q, "v": vector_literal(vec), "n": fetch},
    ).all()
    catalogs = _catalog_sources(session, [r.control_id for r in rows])
    hits: list[dict[str, Any]] = []
    for r in rows:
        source = catalogs.get(r.control_id)
        if catalog and source != catalog:
            continue
        hits.append(
            {
                "control_id": str(r.control_id),
                "control_code": r.code,
                "catalog": source,
                "title_ko": r.title_ko,
                "score": round(float(r.score), 6),
                "vector_rank": r.vector_rank,
                "keyword_rank": r.keyword_rank,
            }
        )
        if len(hits) >= limit:
            break
    return hits


def _catalog_sources(session: Session, control_ids: list[UUID]) -> dict[UUID, str]:
    if not control_ids:
        return {}
    stmt = (
        select(Control.id, ControlCatalog.source)
        .join(ControlCatalog, ControlCatalog.id == Control.catalog_id)
        .where(Control.id.in_(control_ids))
    )
    return {cid: source for cid, source in session.execute(stmt).all()}
