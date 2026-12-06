from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.deps import platform_db, require_platform_role
from app.services import platform_service
from app.services.authz import Principal

router = APIRouter(prefix="/api/v1/platform", tags=["platform"])


class GrantRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    email: str
    role: Literal["operator"] = "operator"  # 부여·회수 대상은 operator뿐


@router.post("/roles", status_code=201)
def grant_role(
    body: GrantRequest,
    principal: Principal = Depends(require_platform_role("developer")),
    session: Session = Depends(platform_db, scope="function"),
) -> dict[str, Any]:
    return platform_service.grant_operator(session, principal, body.email)


@router.delete("/roles")
def revoke_role(
    email: str,
    role: Literal["operator"] = "operator",
    principal: Principal = Depends(require_platform_role("developer")),
    session: Session = Depends(platform_db, scope="function"),
) -> dict[str, Any]:
    return platform_service.revoke_operator(session, principal, email)
