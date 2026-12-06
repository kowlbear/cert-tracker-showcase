"""요구사항 검색 (AI-07).

로직은 services/search_service.py — 코파일럿 search_controls 도구와 같은 함수를 쓴다.
"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.copilot.gateway import GatewayClient, GatewayError, get_gateway
from app.deps import org_db, require_role
from app.errors import ApiError
from app.services import search_service
from app.services.authz import Principal

router = APIRouter(prefix="/api/v1", tags=["search"])


@router.get("/catalog/search")
def search_catalog(
    request: Request,
    q: str = Query(min_length=1, max_length=search_service.MAX_QUERY_LEN),
    limit: int = Query(10, ge=1, le=search_service.MAX_LIMIT),
    catalog: Literal["IEC62443-4-1", "IEC62443-4-2"] | None = None,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
    gateway: GatewayClient = Depends(get_gateway),
) -> dict[str, Any]:
    request_id = getattr(request.state, "request_id", "")
    try:
        items = search_service.search_controls(
            session, q, embed=gateway.embedder(request_id), limit=limit, catalog=catalog
        )
    except search_service.InvalidQuery as exc:
        raise ApiError(422, "validation_error", str(exc)) from exc
    except GatewayError as exc:
        status = 504 if exc.code == "UPSTREAM_TIMEOUT" else 503
        raise ApiError(status, exc.code.lower(), "검색을 잠시 사용할 수 없습니다") from exc
    return {"query": q, "items": items}
