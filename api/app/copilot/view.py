"""화면 문맥(view)과 코파일럿 API 본문 (agent-copilot-spec 2장).

- view 필드는 업무 코드: page, target_code, product_code, control_code (모두 선택).
- page 어휘는 web 이 보내는 값. 모르는 page 는 무시한다(오류 아님).
- 본문에는 회사·사용자 식별자를 받지 않는다(모르는 최상위 필드는 422). 회사·역할은 토큰과 DB에서만.
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.copilot import codes

PAGES: Final = frozenset(
    {
        "dashboard",
        "product_list",
        "product",
        "target_new",
        "target_detail",
        "control_detail",
        "catalog",
        "operator",
        "developer",
        "login",
        "invite",
        # M11b 화면(명세 v2.3 2장)
        "evidence_list",
        "evidence_detail",
        "audit",
        "approvals",
        # M11c 화면(코파일럿 피드백 검토)
        "feedback",
    }
)
CODE_MAX_LEN: Final = 40
QUESTION_MAX_LEN: Final = 1000


class View(BaseModel):
    """화면 문맥. 모르는 page 값과 모르는 필드는 버린다(화면 쪽 변경에 서버가 깨지지 않게)."""

    model_config = ConfigDict(extra="ignore")

    page: str | None = None
    target_code: str | None = Field(default=None, max_length=CODE_MAX_LEN)
    product_code: str | None = Field(default=None, max_length=CODE_MAX_LEN)
    control_code: str | None = Field(default=None, max_length=CODE_MAX_LEN)

    @field_validator("page", mode="before")
    @classmethod
    def _known_page(cls, value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        page = value.strip()
        return page if page in PAGES else None

    @field_validator("target_code", "product_code", "control_code", mode="before")
    @classmethod
    def _strip(cls, value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        value = value.strip()
        return value or None

    @field_validator("control_code", mode="after")
    @classmethod
    def _control_format(cls, value: str | None) -> str | None:
        """요구사항 코드 형식(SM-6, CR 1.7 …)이 아니면 버린다(오류 아님)."""
        if value is None or not codes.is_control_code(value):
            return None
        return codes.control_codes(value)[0]

    def compact(self) -> dict[str, str]:
        return {k: v for k, v in self.model_dump().items() if v}


class SessionCreate(BaseModel):
    """POST /api/v1/copilot/sessions 본문. 회사·사용자 필드는 받지 않는다."""

    model_config = ConfigDict(extra="forbid")

    view: View | None = None


class MessageCreate(BaseModel):
    """POST /api/v1/copilot/sessions/{id}/messages 본문(질문 + 화면 문맥)."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=QUESTION_MAX_LEN)
    view: View | None = None

    @field_validator("question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("질문이 비어 있습니다")
        return value.strip()
