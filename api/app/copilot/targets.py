"""[공개판] 인증 목표 해석 — 원본의 목표 해석 로직은 이 저장소에 없다.

copilot_service 가 쓰는 자료형만 남겼다.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class TargetRef:
    code: str
    standard: str  # "4-1" | "4-2"
    product_code: str | None = None
