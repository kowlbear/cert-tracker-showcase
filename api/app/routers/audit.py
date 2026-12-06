from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.deps import org_db, require_role
from app.services import audit_service
from app.services.authz import Principal

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


def _csv(body: str, name: str) -> Response:
    return Response(
        content="﻿" + body,  # 엑셀에서 한글이 깨지지 않게 BOM
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("")
def list_audit(
    object_type: str | None = None,
    object_id: str | None = None,
    action: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_role("admin")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return audit_service.list_audit(
        session,
        principal,
        object_type=object_type,
        object_id=object_id,
        action=action,
        since=since,
        until=until,
        limit=limit,
        offset=offset,
    )


@router.get("/export")
def export_audit(
    object_type: str | None = None,
    object_id: str | None = None,
    action: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    principal: Principal = Depends(require_role("admin")),
    session: Session = Depends(org_db, scope="function"),
) -> Response:
    body = audit_service.export_audit_csv(
        session,
        principal,
        object_type=object_type,
        object_id=object_id,
        action=action,
        since=since,
        until=until,
    )
    return _csv(body, "audit.csv")


@router.get("/verify")
def verify_chain(
    principal: Principal = Depends(require_role("admin")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return audit_service.verify_chain(session, principal)


@router.get("/approvals")
def approval_history(
    evidence: str | None = None,
    decision: str | None = Query(default=None, pattern="^(submitted|approved|rejected)$"),
    limit: int = Query(default=200, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return audit_service.approval_history(
        session, principal, evidence=evidence, decision=decision, limit=limit, offset=offset
    )


@router.get("/approvals/export")
def export_approvals(
    evidence: str | None = None,
    decision: str | None = Query(default=None, pattern="^(submitted|approved|rejected)$"),
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> Response:
    body = audit_service.export_approval_history_csv(
        session, principal, evidence=evidence, decision=decision
    )
    return _csv(body, "approval-history.csv")
