"""코파일럿 제안 확인·피드백 요청 본문(M9). 회사·사용자 식별자 필드는 없다(토큰에서만 정해진다)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FEEDBACK_REASON_MAX = 500


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DecisionBody(_Strict):
    decision: Literal["accept", "reject"]


class FeedbackBody(_Strict):
    rating: Literal["up", "down"]
    reason: str | None = Field(default=None, max_length=FEEDBACK_REASON_MAX)
