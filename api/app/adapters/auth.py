"""인증 어댑터: AUTH_MODE=dev|entra 구현 교체.

두 모드 모두 API가 쓰는 토큰은 **앱 세션 토큰**(HS256, AUTH_SIGNING_KEY)이다. 회사·역할은 로그인 때
resolve_membership으로 정해져 토큰에 담긴다(`get_principal`은 모드를 모른다).
- dev: 로그인 요청의 이메일을 그대로 믿는다(로컬·테스트 전용).
- entra: Entra External ID의 ID 토큰을 검증(서명·발급자·대상·만료, JWKS 캐시)해 이메일을 얻고,
  그 이메일로만 resolve_membership을 부른다. 토큰의 다른 클레임(그룹·역할·회사)은 쓰지 않는다.
  세션 토큰의 발급자(iss)는 모드마다 달라 서로의 토큰을 받지 않는다.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol
from uuid import UUID

import jwt

from app.config import Settings, entra_audiences, entra_issuer, entra_jwks_url
from app.errors import ApiError

ISSUER = "cert-tracker-dev"
ENTRA_SESSION_ISSUER = "cert-tracker-entra"
UNAUTHORIZED_HEADERS = {"WWW-Authenticate": 'Bearer realm="cert-tracker"'}


def unauthorized(message: str = "인증이 필요합니다") -> ApiError:
    return ApiError(401, "unauthorized", message, UNAUTHORIZED_HEADERS)


@dataclass(frozen=True)
class SessionClaims:
    kind: Literal["member", "platform"]
    subject: str  # member: member_id / platform: 이메일(소문자)
    org_id: UUID | None
    org_role: str | None
    platform_roles: tuple[str, ...]


@dataclass(frozen=True)
class InviteClaims:
    email: str
    org_id: UUID
    member_id: UUID


class AuthAdapter(Protocol):
    def authenticate(self, token: str) -> SessionClaims: ...

    def issue_member_session(self, member_id: UUID, org_id: UUID, org_role: str) -> str: ...

    def issue_platform_session(self, email: str, roles: tuple[str, ...]) -> str: ...

    def sign_invite(self, email: str, org_id: UUID, member_id: UUID) -> str: ...

    def verify_invite(self, token: str) -> InviteClaims: ...


class DevAuthAdapter:
    def __init__(
        self, key: str, session_ttl: timedelta, invite_ttl: timedelta, issuer: str = ISSUER
    ) -> None:
        self._key = key
        self._session_ttl = session_ttl
        self._invite_ttl = invite_ttl
        self._issuer = issuer

    def _encode(self, use: str, ttl: timedelta, claims: dict[str, Any]) -> str:
        now = datetime.now(UTC)
        payload = {"iss": self._issuer, "use": use, "iat": now, "exp": now + ttl, **claims}
        return jwt.encode(payload, self._key, algorithm="HS256")

    def _decode(self, token: str, use: str) -> dict[str, Any]:
        try:
            data = jwt.decode(
                token,
                self._key,
                algorithms=["HS256"],
                issuer=self._issuer,
                options={"require": ["exp", "iat", "iss"]},
            )
        except jwt.ExpiredSignatureError:
            raise unauthorized("세션이 만료되었습니다") from None
        except jwt.InvalidTokenError:
            raise unauthorized("유효하지 않은 토큰입니다") from None
        if data.get("use") != use:
            raise unauthorized("유효하지 않은 토큰입니다")
        return data

    def issue_member_session(self, member_id: UUID, org_id: UUID, org_role: str) -> str:
        return self._encode(
            "session",
            self._session_ttl,
            {"kind": "member", "sub": str(member_id), "org": str(org_id), "role": org_role},
        )

    def issue_platform_session(self, email: str, roles: tuple[str, ...]) -> str:
        return self._encode(
            "session",
            self._session_ttl,
            {"kind": "platform", "sub": email.lower(), "roles": list(roles)},
        )

    def authenticate(self, token: str) -> SessionClaims:
        data = self._decode(token, "session")
        try:
            if data["kind"] == "member":
                return SessionClaims(
                    "member", str(UUID(data["sub"])), UUID(data["org"]), data["role"], ()
                )
            if data["kind"] == "platform":
                return SessionClaims("platform", str(data["sub"]), None, None, tuple(data["roles"]))
        except (KeyError, ValueError, TypeError):
            pass
        raise unauthorized("유효하지 않은 토큰입니다")

    def sign_invite(self, email: str, org_id: UUID, member_id: UUID) -> str:
        return self._encode(
            "invite",
            self._invite_ttl,
            {"sub": email.lower(), "org": str(org_id), "mid": str(member_id)},
        )

    def verify_invite(self, token: str) -> InviteClaims:
        data = self._decode(token, "invite")
        try:
            return InviteClaims(str(data["sub"]), UUID(data["org"]), UUID(data["mid"]))
        except (KeyError, ValueError, TypeError):
            raise unauthorized("유효하지 않은 초대 링크입니다") from None


@dataclass(frozen=True)
class ExternalIdentity:
    """Entra 토큰이 증명한 신원. 회사·역할은 담지 않는다(resolve_membership이 정한다).

    신원 전제(보안): 신원을 `email` 클레임 하나에 묶는다. 테넌트가 로컬 계정(이메일 OTP·비밀번호)만
    쓰고, 이메일을 검증하지 않는 외부 IdP 연동을 두지 않으며, 사용자가 이메일 속성을 바꿀 수 없다는
    구성을 전제한다. 이 전제가 깨지면 다른 구성원으로 로그인될 수 있다.
    후속: member에 외부 주체(tid+oid) 고정 열을 추가해 초대 수락 때 고정하고 이후 로그인에서 일치를
    요구한다(DB 리비전 필요 — 사람 확인).
    """

    email: str  # 소문자
    subject: str  # oid(없으면 sub). 현재는 로그에도 쓰지 않는다(스키마에 저장할 열이 없다)


KeyResolver = Callable[[str], Any]  # 토큰 → 서명 검증 공개 키
ENTRA_ALGORITHMS = ["RS256"]
MAX_EMAIL_LENGTH = 254


class EntraTokenVerifier:
    """Entra External ID 토큰 검증: 서명(RS256만)·발급자·대상·만료.

    공개 키는 JWKS에서 kid로 찾고 캐시한다(PyJWKClient: 목록 캐시 + 모르는 kid면 쿨다운 안에서
    한 번 새로 받는다). 테스트는 key_resolver를 주입한다.

    신원 전제(보안): 신원을 `email` 클레임 하나에 묶는다. 테넌트가 로컬 계정(이메일 OTP·비밀번호)만
    쓰고, 이메일을 검증하지 않는 외부 IdP 연동을 두지 않으며, 사용자가 이메일 속성을 바꿀 수 없다는
    구성을 전제한다. 이 전제가 깨지면 다른 구성원으로 로그인될 수 있다.
    후속: member에 외부 주체(tid+oid) 고정 열을 추가해 초대 수락 때 고정하고 이후 로그인에서 일치를
    요구한다(DB 리비전 필요 — 사람 확인).
    테넌트가 설정돼 있으면 `tid` 클레임이 있어야 하고 같아야 한다. 이메일은 ASCII만 받는다.
    """

    def __init__(
        self,
        *,
        issuer: str,
        audiences: list[str],
        key_resolver: KeyResolver,
        tenant_id: str = "",
        leeway_s: int = 30,
    ) -> None:
        self._issuer = issuer
        self._audiences = audiences
        self._key_resolver = key_resolver
        self._tenant_id = tenant_id.lower()
        self._leeway = leeway_s

    @classmethod
    def from_settings(cls, settings: Settings) -> "EntraTokenVerifier":
        client = jwt.PyJWKClient(
            entra_jwks_url(settings),
            cache_keys=True,
            cache_jwk_set=True,
            lifespan=settings.entra_jwks_cache_s,
            timeout=5,
        )
        return cls(
            issuer=entra_issuer(settings),
            audiences=entra_audiences(settings),
            key_resolver=lambda token: client.get_signing_key_from_jwt(token).key,
            tenant_id=settings.entra_tenant_id,
        )

    def verify(self, token: str) -> ExternalIdentity:
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") not in ENTRA_ALGORITHMS:  # none·HS256 등 혼동 공격 차단
                raise unauthorized("유효하지 않은 토큰입니다")
            key = self._key_resolver(token)
            claims = jwt.decode(
                token,
                key,
                algorithms=ENTRA_ALGORITHMS,
                audience=self._audiences,
                issuer=self._issuer,
                leeway=self._leeway,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except ApiError:
            raise
        except jwt.ExpiredSignatureError:
            raise unauthorized("토큰이 만료되었습니다") from None
        except jwt.PyJWKClientConnectionError:
            raise ApiError(
                503, "identity_provider_unavailable", "로그인 서버에 연결할 수 없습니다"
            ) from None
        except jwt.PyJWTError:  # 서명·발급자·대상·형식·알 수 없는 kid
            raise unauthorized("유효하지 않은 토큰입니다") from None
        tid = claims.get("tid")
        if self._tenant_id and (tid is None or str(tid).lower() != self._tenant_id):
            raise unauthorized("유효하지 않은 토큰입니다")
        email = _email_claim(claims)
        if email is None:
            raise unauthorized("토큰에 이메일이 없습니다")
        return ExternalIdentity(email, str(claims.get("oid") or claims["sub"]))


def _email_claim(claims: dict[str, Any]) -> str | None:
    """`email`(없으면 B2C식 `emails` 첫 값)만 본다. preferred_username·upn은 믿지 않는다."""
    raw: Any = claims.get("email")
    if raw is None and isinstance(claims.get("emails"), list) and claims["emails"]:
        raw = claims["emails"][0]
    if not isinstance(raw, str):
        return None
    stripped = raw.strip()
    if not stripped.isascii():  # str.lower()가 일부 비ASCII 문자를 ASCII로 접는 사례가 있다
        return None
    email = stripped.lower()
    if not email or len(email) > MAX_EMAIL_LENGTH or email.count("@") != 1 or " " in email:
        return None
    return email


class EntraAuthAdapter(DevAuthAdapter):
    """AUTH_MODE=entra. 앱 세션·초대 토큰은 DevAuthAdapter와 같은 서명 방식(발급자만 다르다)."""

    def __init__(
        self,
        key: str,
        session_ttl: timedelta,
        invite_ttl: timedelta,
        verifier: EntraTokenVerifier,
    ) -> None:
        super().__init__(key, session_ttl, invite_ttl, issuer=ENTRA_SESSION_ISSUER)
        self._verifier = verifier

    def verify_external_token(self, token: str) -> ExternalIdentity:
        return self._verifier.verify(token)


def build_auth_adapter(
    settings: Settings, verifier: EntraTokenVerifier | None = None
) -> AuthAdapter:
    session_ttl = timedelta(minutes=settings.session_ttl_minutes)
    invite_ttl = timedelta(hours=settings.invite_ttl_hours)
    if settings.auth_mode == "entra":
        return EntraAuthAdapter(
            settings.auth_signing_key,
            session_ttl,
            invite_ttl,
            verifier or EntraTokenVerifier.from_settings(settings),
        )
    return DevAuthAdapter(settings.auth_signing_key, session_ttl, invite_ttl)
