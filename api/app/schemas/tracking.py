"""카탈로그·제품·목표·요구사항·작업 요청 본문(Pydantic v2). 서비스 함수와 코파일럿 도구가 같이 쓴다.

회사 ID 필드는 어디에도 없다(회사는 토큰에서만 정해진다).
"""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ProductType = Literal["digital_product", "packaging", "process"]
ComponentType = Literal["SAR", "EDR", "HDR", "NDR"]
Scheme = Literal[
    "ISASecure_SDLA",
    "ISASecure_CSA",
    "ISASecure_SSA",
    "IECEE_CB",
    "TUV_mark",
    "TUVSUD_mark",
    "self_assessment",
]
TargetStatus = Literal["preparing", "in_audit", "certified", "expired"]
# 유럽 사이버복원력법(CRA) 제품 분류: 기본, 중요 제품 1등급·2등급, 핵심 제품 (ADR-016)
CraClass = Literal["default", "important_1", "important_2", "critical"]
# 제외 근거: 해당 기능이 없음 / 평가 범위 축소 (ISASecure는 범위 축소 불가)
ExclusionBasis = Literal["not_applicable", "scope"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProductCreate(_Strict):
    code: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=200)
    type: ProductType
    component_type: ComponentType | None = None
    cra_class: CraClass | None = None
    cra_class_basis: str | None = Field(default=None, max_length=2000)  # 분류 판정 근거
    notes: str | None = None


class ProductCraClassSet(_Strict):
    """CRA 제품 분류 판정. 분류를 정하면 근거가 필요하다. null이면 미판정으로 되돌린다."""

    cra_class: CraClass | None
    basis: str = Field(default="", max_length=2000)


class TargetCreate(_Strict):
    code: str = Field(min_length=1, max_length=60)
    name: str | None = Field(default=None, max_length=200)  # 비우면 code
    product: str | None = None  # 제품 UUID 또는 업무 코드
    profile_id: UUID
    scheme: Scheme
    target_level: int | None = Field(default=None, ge=1, le=4)  # 비우면 기준선의 target_level
    cert_body: str | None = None
    prerequisite: str | None = None  # 선행 4-1 목표 UUID 또는 업무 코드 (ADR-016 C10)


class TargetPatch(_Strict):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: TargetStatus | None = None
    cert_body: str | None = None
    cert_no: str | None = None
    valid_until: date | None = None
    prerequisite: str | None = None  # 선행 4-1 목표 UUID 또는 업무 코드. null이면 연결 해제


class TargetControlPatch(_Strict):
    """`applicable`·`excluded` 같은 필드는 받지 않는다(extra=forbid). 제외는 exclusion 경로만."""

    status: str | None = None
    owner_member_id: UUID | None = None
    due_date: date | None = None
    level_target: int | None = Field(default=None, ge=0, le=4)
    level_achieved: int | None = Field(default=None, ge=0, le=4)


class ExclusionAction(_Strict):
    action: Literal["request", "approve", "reject"]
    reason: str = ""  # 비어 있으면 서비스가 422로 거부
    basis: ExclusionBasis = "not_applicable"  # request에서만 쓴다


class TaskCreate(_Strict):
    target: str  # 목표 UUID 또는 업무 코드
    target_control_id: UUID | None = None
    title: str
    assignee_member_id: UUID | None = None
    start_date: date | None = None
    due_date: date | None = None
    milestone: bool = False


class TaskPatch(_Strict):
    title: str | None = None
    assignee_member_id: UUID | None = None
    start_date: date | None = None
    due_date: date | None = None
    milestone: bool | None = None
    done: bool | None = None


class ProfileItem(_Strict):
    control_code: str
    locked: bool = True
    default_target_level: int | None = Field(default=None, ge=0, le=4)


class ProfilePublish(_Strict):
    name: str = Field(min_length=1)
    kind: Literal["role_template", "cert_baseline"] = "cert_baseline"
    standard: str = Field(min_length=1)
    target_level: int | None = Field(default=None, ge=1, le=4)
    version: str = Field(min_length=1)
    source_profile_id: UUID | None = None  # 이전 버전의 항목을 복사
    items: list[ProfileItem] = Field(default_factory=list)  # source_profile_id와 함께 쓰면 추가분
    publish: bool = True
