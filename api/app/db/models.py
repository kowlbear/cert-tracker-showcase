"""SQLAlchemy 2 모델. db/schema.sql + schema_search.sql + 리비전 0002와 일치한다.

스키마의 원본은 SQL이다(여기서 DDL을 만들지 않는다). 컬럼 일치는 tests/db/test_models_match_schema.py가 확인한다.
뷰(v_target_progress, v_target_group_progress)는 모델이 아니라 services가 SQL로 읽는다.
"""

import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import CHAR, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _org() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("organization.id"), nullable=False)


def _fk(table: str, nullable: bool = True) -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id"), nullable=nullable)


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


# ---------- 계정·권한 ----------
class Organization(Base):
    __tablename__ = "organization"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(Text)
    country: Mapped[str] = mapped_column(Text, server_default="KR")
    role_profiles: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("ARRAY['packaging_process']")
    )
    baseline_date: Mapped[date] = mapped_column(Date, server_default=text("DATE '2026-06-01'"))
    allow_self_approval: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = _now()


class Member(Base):
    __tablename__ = "member"
    __table_args__ = (UniqueConstraint("organization_id", "email"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    email: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(Text)
    org_role: Mapped[str] = mapped_column(Text)
    baseline_override: Mapped[date | None] = mapped_column(Date)
    identity_provider: Mapped[str] = mapped_column(Text, server_default="email_invite")
    invited_at: Mapped[datetime] = _now()
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlatformRole(Base):
    __tablename__ = "platform_role"
    id: Mapped[uuid.UUID] = _pk()
    email: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    granted_by: Mapped[str] = mapped_column(Text)
    granted_at: Mapped[datetime] = _now()
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlatformAuditEvent(Base):
    __tablename__ = "platform_audit_event"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor_email: Mapped[str] = mapped_column(Text)
    actor_role: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    object_type: Mapped[str] = mapped_column(Text)
    object_id: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    at: Mapped[datetime] = _now()
    hash_prev: Mapped[str | None] = mapped_column(CHAR(64))
    hash: Mapped[str] = mapped_column(CHAR(64))  # 트리거가 채운다


# ---------- 통제 카탈로그 (RLS 없음) ----------
class ControlCatalog(Base):
    __tablename__ = "control_catalog"
    __table_args__ = (UniqueConstraint("source", "version"),)
    id: Mapped[uuid.UUID] = _pk()
    source: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    published_at: Mapped[date | None] = mapped_column(Date)
    supersedes_id: Mapped[uuid.UUID | None] = _fk("control_catalog")


class Control(Base):
    __tablename__ = "control"
    __table_args__ = (UniqueConstraint("catalog_id", "code"),)
    id: Mapped[uuid.UUID] = _pk()
    catalog_id: Mapped[uuid.UUID] = _fk("control_catalog", nullable=False)
    code: Mapped[str] = mapped_column(Text)
    parent_code: Mapped[str | None] = mapped_column(Text)
    group_code: Mapped[str] = mapped_column(Text)
    group_name_ko: Mapped[str] = mapped_column(Text)
    title_en: Mapped[str] = mapped_column(Text)
    title_ko: Mapped[str] = mapped_column(Text)
    summary_ko: Mapped[str | None] = mapped_column(Text)
    evidence_guide_ko: Mapped[str | None] = mapped_column(Text)
    level_type: Mapped[str] = mapped_column(Text)
    component_scope: Mapped[str] = mapped_column(Text, server_default="all")
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    verified: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class ControlMapping(Base):
    __tablename__ = "control_mapping"
    __table_args__ = (UniqueConstraint("from_control_id", "to_control_id"),)
    id: Mapped[uuid.UUID] = _pk()
    from_control_id: Mapped[uuid.UUID] = _fk("control", nullable=False)
    to_control_id: Mapped[uuid.UUID] = _fk("control", nullable=False)
    relation: Mapped[str] = mapped_column(Text)
    source_ref: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="approved")
    proposed_by: Mapped[str] = mapped_column(Text, server_default="human")


class Profile(Base):
    __tablename__ = "profile"
    __table_args__ = (UniqueConstraint("name", "version"),)
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    standard: Mapped[str] = mapped_column(Text)
    target_level: Mapped[int | None] = mapped_column(SmallInteger)
    version: Mapped[str] = mapped_column(Text)
    published_at: Mapped[date | None] = mapped_column(Date)


class ProfileControl(Base):
    __tablename__ = "profile_control"
    __table_args__ = (UniqueConstraint("profile_id", "control_id"),)
    id: Mapped[uuid.UUID] = _pk()
    profile_id: Mapped[uuid.UUID] = _fk("profile", nullable=False)
    control_id: Mapped[uuid.UUID] = _fk("control", nullable=False)
    locked: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    default_target_level: Mapped[int | None] = mapped_column(SmallInteger)


# ---------- 실행 ----------
class Product(Base):
    __tablename__ = "product"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    component_type: Mapped[str | None] = mapped_column(Text)
    cra_class: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    cra_class_basis: Mapped[str | None] = mapped_column(Text)
    cra_class_decided_by: Mapped[uuid.UUID | None] = _fk("member")
    cra_class_decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CertificationTarget(Base):
    __tablename__ = "certification_target"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    product_id: Mapped[uuid.UUID | None] = _fk("product")
    profile_id: Mapped[uuid.UUID] = _fk("profile", nullable=False)
    standard: Mapped[str] = mapped_column(Text)
    scheme: Mapped[str] = mapped_column(Text)
    target_level: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(Text, server_default="preparing")
    cert_body: Mapped[str | None] = mapped_column(Text)
    cert_no: Mapped[str | None] = mapped_column(Text)
    valid_until: Mapped[date | None] = mapped_column(Date)
    prerequisite_target_id: Mapped[uuid.UUID | None] = _fk("certification_target")
    created_at: Mapped[datetime] = _now()


class TargetControl(Base):
    __tablename__ = "target_control"
    __table_args__ = (UniqueConstraint("target_id", "control_id"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    target_id: Mapped[uuid.UUID] = _fk("certification_target", nullable=False)
    control_id: Mapped[uuid.UUID] = _fk("control", nullable=False)
    applicable: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    exclusion_reason: Mapped[str | None] = mapped_column(Text)
    exclusion_requested_by: Mapped[uuid.UUID | None] = _fk("member")
    exclusion_approved_by: Mapped[uuid.UUID | None] = _fk("member")
    exclusion_basis: Mapped[str | None] = mapped_column(Text)
    level_target: Mapped[int | None] = mapped_column(SmallInteger)
    level_achieved: Mapped[int | None] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(Text, server_default="not_started")
    owner_member_id: Mapped[uuid.UUID | None] = _fk("member")
    due_date: Mapped[date | None] = mapped_column(Date)
    updated_at: Mapped[datetime] = _now()


class Task(Base):
    __tablename__ = "task"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    target_id: Mapped[uuid.UUID] = _fk("certification_target", nullable=False)
    target_control_id: Mapped[uuid.UUID | None] = _fk("target_control")
    title: Mapped[str] = mapped_column(Text)
    assignee_member_id: Mapped[uuid.UUID | None] = _fk("member")
    start_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    depends_on: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), server_default=text("'{}'")
    )
    milestone: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = _fk("member")
    source: Mapped[str] = mapped_column(Text, server_default="user")


# ---------- 증적·승인 ----------
class Evidence(Base):
    __tablename__ = "evidence"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    code: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    current_version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    expiry_date: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID | None] = _fk("member")


class EvidenceVersion(Base):
    __tablename__ = "evidence_version"
    __table_args__ = (UniqueConstraint("evidence_id", "version"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    evidence_id: Mapped[uuid.UUID] = _fk("evidence", nullable=False)
    version: Mapped[int] = mapped_column(Integer)
    blob_path: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(CHAR(64))
    uploaded_by: Mapped[uuid.UUID] = _fk("member", nullable=False)
    uploaded_at: Mapped[datetime] = _now()
    approval_status: Mapped[str] = mapped_column(Text, server_default="draft")


class EvidenceLink(Base):
    __tablename__ = "evidence_link"
    __table_args__ = (UniqueConstraint("evidence_id", "target_control_id"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    evidence_id: Mapped[uuid.UUID] = _fk("evidence", nullable=False)
    target_control_id: Mapped[uuid.UUID] = _fk("target_control", nullable=False)
    linked_by: Mapped[uuid.UUID | None] = _fk("member")
    linked_at: Mapped[datetime] = _now()
    source: Mapped[str] = mapped_column(Text, server_default="user")


class ReviewStep(Base):
    __tablename__ = "review_step"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    evidence_version_id: Mapped[uuid.UUID] = _fk("evidence_version", nullable=False)
    stage: Mapped[str] = mapped_column(Text)
    actor_member_id: Mapped[uuid.UUID] = _fk("member", nullable=False)
    decision: Mapped[str] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = _now()


class AuditEvent(Base):
    __tablename__ = "audit_event"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[uuid.UUID] = _org()
    actor_kind: Mapped[str] = mapped_column(Text)
    actor_member_id: Mapped[uuid.UUID | None] = _fk("member")
    action: Mapped[str] = mapped_column(Text)
    object_type: Mapped[str] = mapped_column(Text)
    object_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    object_version: Mapped[int | None] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    at: Mapped[datetime] = _now()
    hash_prev: Mapped[str | None] = mapped_column(CHAR(64))
    hash: Mapped[str] = mapped_column(CHAR(64))  # 트리거가 채운다


# ---------- 코파일럿 ----------
class CopilotSession(Base):
    __tablename__ = "copilot_session"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    member_id: Mapped[uuid.UUID] = _fk("member", nullable=False)
    view_context: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    started_at: Mapped[datetime] = _now()


class CopilotMessage(Base):
    __tablename__ = "copilot_message"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    session_id: Mapped[uuid.UUID] = _fk("copilot_session", nullable=False)
    role: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    tool_name: Mapped[str | None] = mapped_column(Text)
    tool_args: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    model: Mapped[str | None] = mapped_column(Text)
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _now()
    request_id: Mapped[str | None] = mapped_column(Text)
    scenario: Mapped[str | None] = mapped_column(Text)
    first_token_ms: Mapped[int | None] = mapped_column(Integer)
    citation_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    revisions: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class CopilotProposal(Base):
    __tablename__ = "copilot_proposal"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    session_id: Mapped[uuid.UUID] = _fk("copilot_session", nullable=False)
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    decided_by: Mapped[uuid.UUID | None] = _fk("member")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now() + interval '24 hours'")
    )
    message_id: Mapped[uuid.UUID | None] = _fk("copilot_message")


class CopilotFeedback(Base):
    __tablename__ = "copilot_feedback"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    message_id: Mapped[uuid.UUID] = _fk("copilot_message", nullable=False)
    member_id: Mapped[uuid.UUID] = _fk("member", nullable=False)
    rating: Mapped[int] = mapped_column(SmallInteger)
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


# ---------- 연동 기반 훅 ----------
class Supplier(Base):
    __tablename__ = "supplier"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    contact_email: Mapped[str | None] = mapped_column(Text)


class ExternalRef(Base):
    __tablename__ = "external_ref"
    __table_args__ = (
        UniqueConstraint("organization_id", "system_name", "entity_type", "external_id"),
    )
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    entity_type: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    system: Mapped[str] = mapped_column(Text)
    system_name: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str] = mapped_column(Text)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImportBatch(Base):
    __tablename__ = "import_batch"
    __table_args__ = (UniqueConstraint("organization_id", "idempotency_key"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    entity_type: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="staged")
    total: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    failed: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    created_at: Mapped[datetime] = _now()


class ImportRow(Base):
    __tablename__ = "import_row"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    batch_id: Mapped[uuid.UUID] = _fk("import_batch", nullable=False)
    row_no: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    error: Mapped[str | None] = mapped_column(Text)


class OutboxEvent(Base):
    __tablename__ = "outbox_event"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    type: Mapped[str] = mapped_column(Text)
    schema_version: Mapped[str] = mapped_column(Text, server_default="v1")
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _now()
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------- 검색 (파생 데이터) ----------
class ControlEmbedding(Base):
    __tablename__ = "control_embedding"
    control_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("control.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(Text, server_default="embed")
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Any] = mapped_column(Vector(1024))
    updated_at: Mapped[datetime] = _now()


class EvidenceEmbedding(Base):
    __tablename__ = "evidence_embedding"
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("evidence.id", ondelete="CASCADE"), primary_key=True
    )
    organization_id: Mapped[uuid.UUID] = _org()
    model: Mapped[str] = mapped_column(Text, server_default="embed")
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Any] = mapped_column(Vector(1024))
    updated_at: Mapped[datetime] = _now()
