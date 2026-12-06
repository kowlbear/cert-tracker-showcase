from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.adapters.auth import AuthAdapter
from app.adapters.mail import Mailer
from app.config import Settings
from app.db.session import SessionFactory, get_session_factory
from app.deps import get_auth, get_mailer, get_settings_dep, org_db, require_role
from app.services import member_service
from app.services.authz import Principal

router = APIRouter(prefix="/api/v1", tags=["members"])


class InviteRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")  # 회사 ID 같은 필드는 받지 않는다(무시)
    email: str
    org_role: Literal["admin", "editor", "viewer"]


@router.get("/members")
def list_members(
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return {"items": member_service.list_members(session, principal)}


@router.get("/members/{member_id}")
def get_member(
    member_id: UUID,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return member_service.get_member(session, principal, member_id)


@router.post("/members/invite", status_code=201)
def invite(
    body: InviteRequest,
    principal: Principal = Depends(require_role("admin")),
    factory: SessionFactory = Depends(get_session_factory),
    auth: AuthAdapter = Depends(get_auth),
    mailer: Mailer = Depends(get_mailer),
    settings: Settings = Depends(get_settings_dep),
) -> dict[str, Any]:
    return member_service.invite_member(
        factory,
        principal,
        email=body.email,
        org_role=body.org_role,
        auth=auth,
        mailer=mailer,
        settings=settings,
    )
