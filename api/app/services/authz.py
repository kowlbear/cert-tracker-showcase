"""요청 주체와 권한 검사. 라우터 의존성과 서비스 함수가 같은 함수를 쓴다(이중 검사)."""

from dataclasses import dataclass
from uuid import UUID

from app.adapters.auth import SessionClaims
from app.errors import ApiError

ORG_ROLE_RANK = {"viewer": 1, "editor": 2, "admin": 3}
PLATFORM_ROLES = ("developer", "operator")


@dataclass(frozen=True)
class Principal:
    kind: str  # member | platform
    subject: str  # member_id 또는 플랫폼 계정 이메일
    org_id: UUID | None = None
    org_role: str | None = None
    platform_roles: frozenset[str] = frozenset()

    @classmethod
    def from_claims(cls, claims: SessionClaims) -> "Principal":
        return cls(
            claims.kind,
            claims.subject,
            claims.org_id,
            claims.org_role,
            frozenset(claims.platform_roles),
        )

    @property
    def member_id(self) -> UUID:
        if self.kind != "member":
            raise ApiError(403, "forbidden", "회사 구성원만 사용할 수 있습니다")
        return UUID(self.subject)

    @property
    def organization_id(self) -> UUID:
        if self.kind != "member" or self.org_id is None:
            raise ApiError(403, "forbidden", "회사 구성원만 사용할 수 있습니다")
        return self.org_id


def ensure_org_role(principal: Principal, minimum: str) -> None:
    """회사 역할이 minimum 이상(admin > editor > viewer)이어야 한다."""
    if principal.kind != "member" or principal.org_id is None:
        raise ApiError(403, "forbidden", "회사 구성원만 사용할 수 있습니다")
    if ORG_ROLE_RANK.get(principal.org_role or "", 0) < ORG_ROLE_RANK[minimum]:
        raise ApiError(403, "forbidden", "권한이 부족합니다")


def ensure_platform_role(principal: Principal, role: str) -> None:
    """플랫폼 역할은 정확히 일치해야 한다(developer가 operator를 자동 포함하지 않는다)."""
    if principal.kind != "platform" or role not in principal.platform_roles:
        raise ApiError(403, "forbidden", "플랫폼 권한이 부족합니다")
