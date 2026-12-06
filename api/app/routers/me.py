from typing import Any

from fastapi import APIRouter, Depends

from app.db.session import SessionFactory, get_session_factory, login_session, org_session
from app.deps import get_principal
from app.services import member_service
from app.services.authz import Principal
from app.services.platform_service import active_roles

router = APIRouter(prefix="/api/v1", tags=["me"])


@router.get("/me")
def me(
    principal: Principal = Depends(get_principal),
    factory: SessionFactory = Depends(get_session_factory),
) -> dict[str, Any]:
    if principal.kind == "platform":  # 회사 컨텍스트 없음. 유효 역할은 DB에서 다시 읽는다
        with login_session(factory) as session:
            roles = list(active_roles(session, principal.subject))
        return {"kind": "platform", "email": principal.subject, "platform_roles": roles}
    with org_session(principal.organization_id, factory) as session:
        return member_service.get_me(session, principal)
