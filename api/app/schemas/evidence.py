"""증적·연결·검토 요청 본문. 회사 ID 필드는 없다(토큰에서만 정해진다)."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

EvidenceStatus = Literal["draft", "pending", "approved", "rejected"]
ReviewAction = Literal["submit", "approve", "reject"]
EVIDENCE_TYPE_PATTERN = r"^[a-z][a-z0-9_]{0,39}$"  # procedure, design, test_report, record ...


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceMeta(_Strict):
    """멀티파트 폼 필드를 모은 값. 파일은 따로 받는다."""

    title: str = Field(min_length=1, max_length=200)
    type: str = Field(pattern=EVIDENCE_TYPE_PATTERN)
    description: str | None = Field(default=None, max_length=4000)
    expiry_date: date | None = None


class LinkCreate(_Strict):
    """요구사항 지정: target_control_ids, 또는 (target + control_codes) 중 하나 이상."""

    target_control_ids: list[UUID] = Field(default_factory=list, max_length=200)
    target: str | None = None  # 목표 UUID 또는 업무 코드(T-...)
    control_codes: list[str] = Field(default_factory=list, max_length=200)


class ReviewBody(_Strict):
    action: ReviewAction
    comment: str | None = Field(default=None, max_length=2000)
