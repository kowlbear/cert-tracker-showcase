"""요구사항 하위 작업(task) CRUD. 쓰기는 editor 이상, 변경마다 audit_event를 추가한다."""

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import CertificationTarget, Control, TargetControl, Task
from app.errors import ApiError
from app.schemas.tracking import TaskCreate, TaskPatch
from app.services.authz import Principal, ensure_org_role
from app.services.common import (
    audit,
    ensure_member_in_org,
    get_target_control,
    iso,
    not_found,
    resolve_target,
    sid,
)


def _view(session: Session, task: Task) -> dict[str, Any]:
    target_code = session.scalar(
        select(CertificationTarget.code).where(CertificationTarget.id == task.target_id)
    )
    control_code = None
    if task.target_control_id is not None:
        control_code = session.scalar(
            select(Control.code)
            .join(TargetControl, TargetControl.control_id == Control.id)
            .where(TargetControl.id == task.target_control_id)
        )
    return {
        "task_id": str(task.id),
        "target_id": str(task.target_id),
        "target_code": target_code,
        "target_control_id": sid(task.target_control_id),
        "control_code": control_code,
        "title": task.title,
        "assignee_member_id": sid(task.assignee_member_id),
        "start_date": iso(task.start_date),
        "due_date": iso(task.due_date),
        "milestone": task.milestone,
        "done_at": iso(task.done_at),
        "created_by": sid(task.created_by),
        "source": task.source,
    }


def _get(session: Session, task_id: UUID) -> Task:
    task = session.get(Task, task_id)
    if task is None:
        raise not_found("작업")
    return task


def _check_dates(start: Any, due: Any) -> None:
    if start is not None and due is not None and due < start:
        raise ApiError(422, "validation_error", "기한은 시작일보다 빠를 수 없습니다")


def list_tasks(
    session: Session,
    principal: Principal,
    *,
    target_ref: str | UUID | None = None,
    target_control_id: UUID | None = None,
    open_only: bool = False,
) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")
    stmt = select(Task).order_by(Task.due_date.nulls_last(), Task.title, Task.id)
    if target_ref:
        stmt = stmt.where(Task.target_id == resolve_target(session, target_ref).id)
    if target_control_id:
        stmt = stmt.where(Task.target_control_id == target_control_id)
    if open_only:
        stmt = stmt.where(Task.done_at.is_(None))
    return {"items": [_view(session, t) for t in session.scalars(stmt)]}


def get_task(session: Session, principal: Principal, task_id: UUID) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")
    return _view(session, _get(session, task_id))


def create_task(
    session: Session,
    principal: Principal,
    body: TaskCreate,
    *,
    source: str = "user",
    audit_extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """source 는 출처(user | copilot_proposal), audit_extra 는 감사 payload 에 더할 값(M9)."""
    ensure_org_role(principal, "editor")
    title = body.title.strip()
    if not title:
        raise ApiError(422, "validation_error", "작업 제목이 필요합니다")
    _check_dates(body.start_date, body.due_date)
    target = resolve_target(session, body.target)
    if body.target_control_id is not None:
        tc = get_target_control(session, body.target_control_id)
        if tc.target_id != target.id:
            raise ApiError(422, "validation_error", "요구사항이 이 목표의 것이 아닙니다")
    if body.assignee_member_id is not None:
        ensure_member_in_org(session, body.assignee_member_id)
    task = Task(
        organization_id=principal.organization_id,
        target_id=target.id,
        target_control_id=body.target_control_id,
        title=title,
        assignee_member_id=body.assignee_member_id,
        start_date=body.start_date,
        due_date=body.due_date,
        milestone=body.milestone,
        created_by=principal.member_id,
        source=source,
    )
    session.add(task)
    session.flush()
    audit(
        session,
        principal,
        "task.create",
        "task",
        task.id,
        {"target_code": target.code, "title": title, **(audit_extra or {})},
    )
    return _view(session, task)


def update_task(
    session: Session, principal: Principal, task_id: UUID, body: TaskPatch
) -> dict[str, Any]:
    ensure_org_role(principal, "editor")
    task = _get(session, task_id)
    changes = body.model_dump(exclude_unset=True)
    done = changes.pop("done", None)
    if "title" in changes:
        title = (changes["title"] or "").strip()
        if not title:
            raise ApiError(422, "validation_error", "작업 제목이 필요합니다")
        changes["title"] = title
    if changes.get("milestone", True) is None:
        raise ApiError(422, "validation_error", "milestone은 비울 수 없습니다")
    if changes.get("assignee_member_id") is not None:
        ensure_member_in_org(session, changes["assignee_member_id"])
    _check_dates(changes.get("start_date", task.start_date), changes.get("due_date", task.due_date))
    diff: dict[str, Any] = {}
    for field, value in changes.items():
        old = getattr(task, field)
        if old != value:
            diff[field] = [_plain(old), _plain(value)]
            setattr(task, field, value)
    if done is True and task.done_at is None:
        task.done_at = func.now()
        diff["done"] = [False, True]
    elif done is False and task.done_at is not None:
        task.done_at = None
        diff["done"] = [True, False]
    if diff:
        session.flush()
        session.refresh(task)
        audit(session, principal, "task.update", "task", task.id, {"changes": diff})
    return _view(session, task)


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | str):
        return value
    return iso(value) if hasattr(value, "isoformat") else str(value)


def delete_task(session: Session, principal: Principal, task_id: UUID) -> dict[str, Any]:
    ensure_org_role(principal, "editor")
    task = _get(session, task_id)
    view = _view(session, task)
    session.delete(task)
    session.flush()
    audit(session, principal, "task.delete", "task", task_id, {"title": task.title})
    return {"task_id": str(task_id), "deleted": True, "target_code": view["target_code"]}
