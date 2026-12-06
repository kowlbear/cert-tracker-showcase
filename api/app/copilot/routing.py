"""[공개판] 질문 라우팅 — 원본의 규칙·모델 라우터는 이 저장소에 없다.

copilot_service 가 쓰는 자료형만 남겼다.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class EvidenceTitle:
    code: str
    title: str
