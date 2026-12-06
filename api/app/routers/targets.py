from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.deps import org_db, require_role, today_dep
from app.schemas.tracking import (
    ExclusionAction,
    TargetControlPatch,
    TargetCreate,
    TargetPatch,
    TaskCreate,
    TaskPatch,
)
from app.services import progress_service, target_service, task_service, tracking_service
from app.services.authz import Principal
from app.services.scheme_rules import rules_view

router = APIRouter(prefix="/api/v1", tags=["targets"])


@router.get("/dashboard")
def dashboard(
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
    today: date = Depends(today_dep),
) -> dict[str, Any]:
    return progress_service.get_overview(session, principal, today=today)


@router.get("/scheme-rules")
def scheme_rules(
    principal: Principal = Depends(require_role("viewer")),
) -> dict[str, Any]:
    """인증 방식 규칙과 규칙 버전·확인일(ADR-016). 회사 데이터가 아니라 DB를 쓰지 않는다."""
    return rules_view()


@router.get("/targets")
def list_targets(
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return target_service.list_targets(session, principal)


@router.post("/targets", status_code=201)
def create_target(
    body: TargetCreate,
    principal: Principal = Depends(require_role("admin")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return target_service.create_target(session, principal, body)


@router.get("/targets/{ref}")
def get_target(
    ref: str,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return target_service.get_target(session, principal, ref)


@router.patch("/targets/{ref}")
def update_target(
    ref: str,
    body: TargetPatch,
    principal: Principal = Depends(require_role("admin")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return target_service.update_target(session, principal, ref, body)


@router.get("/targets/{ref}/controls")
def list_target_controls(
    ref: str,
    group: str | None = None,
    status: str | None = None,
    gap: bool = False,
    limit: int = Query(500, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return progress_service.list_target_controls(
        session,
        principal,
        ref,
        group_code=group,
        status=status,
        gap_only=gap,
        limit=limit,
        offset=offset,
    )


@router.get("/targets/{ref}/progress")
def target_progress(
    ref: str,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return progress_service.get_target_progress(session, principal, ref)


@router.get("/target-controls/{target_control_id}")
def get_target_control(
    target_control_id: UUID,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return tracking_service.get_target_control_detail(session, principal, target_control_id)


@router.patch("/target-controls/{target_control_id}")
def update_target_control(
    target_control_id: UUID,
    body: TargetControlPatch,
    principal: Principal = Depends(require_role("editor")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return tracking_service.update_target_control(session, principal, target_control_id, body)


@router.post("/target-controls/{target_control_id}/exclusion")
def exclusion(
    target_control_id: UUID,
    body: ExclusionAction,
    principal: Principal = Depends(
        require_role("editor")
    ),  # 승인·반려의 admin 검사는 서비스가 한다
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return tracking_service.decide_exclusion(session, principal, target_control_id, body)


@router.get("/deadlines")
def deadlines(
    days: int = Query(progress_service.DEFAULT_WINDOW_DAYS),
    target: str | None = None,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
    today: date = Depends(today_dep),
) -> dict[str, Any]:
    return progress_service.list_deadlines(
        session, principal, today=today, days=days, target_ref=target
    )


@router.get("/tasks")
def list_tasks(
    target: str | None = None,
    target_control_id: UUID | None = None,
    open_only: bool = False,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return task_service.list_tasks(
        session,
        principal,
        target_ref=target,
        target_control_id=target_control_id,
        open_only=open_only,
    )


@router.post("/tasks", status_code=201)
def create_task(
    body: TaskCreate,
    principal: Principal = Depends(require_role("editor")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return task_service.create_task(session, principal, body)


@router.get("/tasks/{task_id}")
def get_task(
    task_id: UUID,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return task_service.get_task(session, principal, task_id)


@router.patch("/tasks/{task_id}")
def update_task(
    task_id: UUID,
    body: TaskPatch,
    principal: Principal = Depends(require_role("editor")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return task_service.update_task(session, principal, task_id, body)


@router.delete("/tasks/{task_id}")
def delete_task(
    task_id: UUID,
    principal: Principal = Depends(require_role("editor")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return task_service.delete_task(session, principal, task_id)
