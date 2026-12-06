from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from app.adapters.auth import AuthAdapter
from app.config import Settings, entra_audiences
from app.db.session import SessionFactory, get_session_factory
from app.deps import get_auth, get_settings_dep
from app.errors import ApiError
from app.services import auth_service

router = APIRouter(prefix="/api/v1", tags=["auth"])


class DevLoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    email: str
    # 여러 회사에 속한 이메일의 후보 선택용. resolve_membership 결과에 없으면 거부된다.
    organization_id: UUID | None = None


class PlatformLoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    email: str


class AcceptInvitationRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    token: str
    display_name: str | None = Field(default=None, max_length=100)  # 선택. 없으면 "초대 대기" 유지
    id_token: str | None = Field(
        default=None, max_length=8192
    )  # entra 모드: 본인 확인용 Entra 토큰


class EntraLoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id_token: str = Field(max_length=8192)
    # 여러 회사에 속한 구성원의 선택용. 후보에 없으면 거부된다(회사를 정하지 못한다)
    organization_id: UUID | None = None


class EntraPlatformLoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id_token: str = Field(max_length=8192)


class EntraPublicConfig(BaseModel):
    tenant_subdomain: str
    client_id: str
    authority: str


class AuthConfigResponse(BaseModel):
    mode: str
    entra: EntraPublicConfig | None
    demo_notice: bool = False


@router.get("/auth/config", response_model=AuthConfigResponse)
def auth_config(
    response: Response, settings: Settings = Depends(get_settings_dep)
) -> AuthConfigResponse:
    """로그인 화면이 읽는 공개 설정(인증 없음). 클라이언트 ID·테넌트 서브도메인은 공개 식별자이고,
    서명 키·테넌트 ID·발급자·JWKS 주소는 내보내지 않는다."""
    response.headers["Cache-Control"] = "no-store"  # 배포 설정이 바뀌면 바로 반영되게
    entra: EntraPublicConfig | None = None
    if settings.auth_mode == "entra":
        client_id = next(iter(entra_audiences(settings)), "")  # 쉼표 목록이면 첫 값이 SPA 앱
        sub = settings.entra_tenant_subdomain
        if sub and client_id:
            entra = EntraPublicConfig(
                tenant_subdomain=sub,
                client_id=client_id,
                authority=f"https://{sub}.ciamlogin.com/",
            )
    return AuthConfigResponse(
        mode=settings.auth_mode, entra=entra, demo_notice=settings.demo_notice
    )


def _require_dev(settings: Settings) -> None:
    if settings.auth_mode != "dev":
        raise ApiError(404, "not_found", "개발용 로그인은 AUTH_MODE=dev에서만 쓸 수 있습니다")


def _require_entra(settings: Settings) -> None:
    if settings.auth_mode != "entra":
        raise ApiError(404, "not_found", "Entra 로그인은 AUTH_MODE=entra에서만 쓸 수 있습니다")


@router.post("/auth/dev-login")
def dev_login(
    body: DevLoginRequest,
    settings: Settings = Depends(get_settings_dep),
    auth: AuthAdapter = Depends(get_auth),
    factory: SessionFactory = Depends(get_session_factory),
) -> dict[str, Any]:
    _require_dev(settings)
    return auth_service.dev_login(factory, auth, settings, body.email, body.organization_id)


@router.post("/auth/dev-login/platform")
def dev_login_platform(
    body: PlatformLoginRequest,
    settings: Settings = Depends(get_settings_dep),
    auth: AuthAdapter = Depends(get_auth),
    factory: SessionFactory = Depends(get_session_factory),
) -> dict[str, Any]:
    _require_dev(settings)
    return auth_service.dev_login_platform(factory, auth, settings, body.email)


@router.post("/auth/entra/login")
def entra_login(
    body: EntraLoginRequest,
    settings: Settings = Depends(get_settings_dep),
    auth: AuthAdapter = Depends(get_auth),
    factory: SessionFactory = Depends(get_session_factory),
) -> dict[str, Any]:
    _require_entra(settings)
    return auth_service.entra_login(factory, auth, settings, body.id_token, body.organization_id)


@router.post("/auth/entra/login/platform")
def entra_login_platform(
    body: EntraPlatformLoginRequest,
    settings: Settings = Depends(get_settings_dep),
    auth: AuthAdapter = Depends(get_auth),
    factory: SessionFactory = Depends(get_session_factory),
) -> dict[str, Any]:
    _require_entra(settings)
    return auth_service.entra_login_platform(factory, auth, settings, body.id_token)


@router.post("/invitations/accept")
def accept_invitation(
    body: AcceptInvitationRequest,
    settings: Settings = Depends(get_settings_dep),
    auth: AuthAdapter = Depends(get_auth),
    factory: SessionFactory = Depends(get_session_factory),
) -> dict[str, Any]:
    return auth_service.accept_invitation(
        factory, auth, settings, body.token, body.display_name, body.id_token
    )
