from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.adapters.storage import Storage
from app.config import Settings
from app.deps import get_settings_dep, org_db, require_role
from app.schemas.evidence import EVIDENCE_TYPE_PATTERN, EvidenceMeta, LinkCreate, ReviewBody
from app.services import evidence_service
from app.services.authz import Principal

router = APIRouter(prefix="/api/v1", tags=["evidence"])


def get_storage(request: Request) -> Storage:
    return request.app.state.storage


def _read(upload: UploadFile, settings: Settings) -> bytes:
    """상한+1 바이트까지만 읽는다(너무 큰 파일은 서비스가 413으로 거부)."""
    return upload.file.read(settings.max_upload_bytes + 1)


@router.get("/evidence")
def list_evidence(
    q: str | None = Query(default=None, max_length=200),
    status: str | None = Query(default=None, pattern="^(draft|pending|approved|rejected)$"),
    type: str | None = Query(default=None, pattern=EVIDENCE_TYPE_PATTERN),
    target: str | None = None,
    control_code: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return evidence_service.list_evidence(
        session,
        principal,
        q=q,
        status=status,
        type=type,
        target=target,
        control_code=control_code,
        limit=limit,
        offset=offset,
    )


@router.post("/evidence", status_code=201)
def create_evidence(
    title: Annotated[str, Form(min_length=1, max_length=200)],
    type: Annotated[str, Form(pattern=EVIDENCE_TYPE_PATTERN)],
    file: Annotated[UploadFile, File()],
    description: Annotated[str | None, Form(max_length=4000)] = None,
    expiry_date: Annotated[str | None, Form()] = None,
    principal: Principal = Depends(require_role("editor")),
    session: Session = Depends(org_db, scope="function"),
    storage: Storage = Depends(get_storage),
    settings: Settings = Depends(get_settings_dep),
) -> dict[str, Any]:
    meta = EvidenceMeta(
        title=title, type=type, description=description, expiry_date=expiry_date or None
    )
    return evidence_service.create_evidence(
        session,
        principal,
        storage,
        meta,
        filename=file.filename,
        content_type=file.content_type,
        data=_read(file, settings),
        max_bytes=settings.max_upload_bytes,
    )


@router.get("/evidence/{ref}")
def get_evidence(
    ref: str,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return evidence_service.get_evidence(session, principal, ref)


@router.post("/evidence/{ref}/versions", status_code=201)
def add_version(
    ref: str,
    file: Annotated[UploadFile, File()],
    principal: Principal = Depends(require_role("editor")),
    session: Session = Depends(org_db, scope="function"),
    storage: Storage = Depends(get_storage),
    settings: Settings = Depends(get_settings_dep),
) -> dict[str, Any]:
    return evidence_service.add_version(
        session,
        principal,
        storage,
        ref,
        filename=file.filename,
        content_type=file.content_type,
        data=_read(file, settings),
        max_bytes=settings.max_upload_bytes,
    )


@router.get("/evidence/{ref}/links")
def list_links(
    ref: str,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return evidence_service.list_links(session, principal, ref)


@router.post("/evidence/{ref}/links", status_code=201)
def link_evidence(
    ref: str,
    body: LinkCreate,
    principal: Principal = Depends(require_role("editor")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return evidence_service.link_evidence(session, principal, ref, body)


@router.delete("/evidence/{ref}/links")
def unlink_evidence(
    ref: str,
    target_control_id: list[UUID] = Query(default_factory=list),
    principal: Principal = Depends(require_role("editor")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    """해제할 요구사항은 쿼리 `target_control_id`(여러 번 가능)로 받는다."""
    return evidence_service.unlink_evidence(session, principal, ref, target_control_id)


@router.get("/target-controls/{target_control_id}/evidence")
def evidence_of_target_control(
    target_control_id: UUID,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return evidence_service.list_evidence_for_target_control(session, principal, target_control_id)


@router.get("/evidence-versions/{version_id}/file")
def download_file(
    version_id: UUID,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
    storage: Storage = Depends(get_storage),
) -> Response:
    out = evidence_service.download_version(session, principal, storage, version_id)
    filename = f"{out['evidence_code']}_v{out['version']}"
    return Response(
        content=out["data"],
        media_type=out["content_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-SHA256": out["sha256"],
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/evidence-versions/{version_id}/review")
def review_version(
    version_id: UUID,
    body: ReviewBody,
    principal: Principal = Depends(require_role("editor")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return evidence_service.review(session, principal, version_id, body)
