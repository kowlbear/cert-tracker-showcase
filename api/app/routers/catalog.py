from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.orm import Session

from app.deps import platform_db, reader_db, require_platform_role, today_dep
from app.errors import ApiError
from app.schemas.tracking import ProfilePublish
from app.services import catalog_service
from app.services.authz import Principal

router = APIRouter(prefix="/api/v1", tags=["catalog"])
Reader = tuple[Principal, Session]
MAX_CSV_BYTES = 5 * 1024 * 1024


@router.get("/catalog/{source}/controls")
def list_catalog_controls(
    source: str,
    group: str | None = None,
    component: str | None = None,
    limit: int = Query(500, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    ctx: Reader = Depends(reader_db, scope="function"),
) -> dict[str, Any]:
    principal, session = ctx
    return catalog_service.list_controls(
        session,
        principal,
        source,
        group_code=group,
        component_scope=component,
        limit=limit,
        offset=offset,
    )


@router.get("/controls/{code}")
def get_control(
    code: str,
    catalog: str | None = None,
    ctx: Reader = Depends(reader_db, scope="function"),
) -> dict[str, Any]:
    principal, session = ctx
    return catalog_service.get_control(session, principal, code, catalog)


@router.post("/catalog/import")
async def import_catalog(
    source: str = Form(...),
    version: str = Form(...),
    file: UploadFile = File(...),
    principal: Principal = Depends(require_platform_role("operator")),
    session: Session = Depends(platform_db, scope="function"),
    today: date = Depends(today_dep),
) -> dict[str, Any]:
    content = await file.read(MAX_CSV_BYTES + 1)
    if len(content) > MAX_CSV_BYTES:
        raise ApiError(400, "bad_request", "파일이 너무 큽니다(최대 5MB)")
    return catalog_service.import_catalog(
        session, principal, source=source, version=version, content=content, today=today
    )


@router.get("/profiles")
def list_profiles(ctx: Reader = Depends(reader_db, scope="function")) -> dict[str, Any]:
    principal, session = ctx
    return catalog_service.list_profiles(session, principal)


@router.get("/profiles/{profile_id}")
def get_profile(
    profile_id: UUID, ctx: Reader = Depends(reader_db, scope="function")
) -> dict[str, Any]:
    principal, session = ctx
    return catalog_service.get_profile(session, principal, profile_id)


@router.post("/profiles", status_code=201)
def publish_profile(
    body: ProfilePublish,
    principal: Principal = Depends(require_platform_role("operator")),
    session: Session = Depends(platform_db, scope="function"),
    today: date = Depends(today_dep),
) -> dict[str, Any]:
    return catalog_service.publish_profile(session, principal, body, today)
