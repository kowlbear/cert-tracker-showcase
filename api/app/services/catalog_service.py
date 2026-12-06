"""통제 카탈로그·기준선(프로파일). 카탈로그는 회사 공통(RLS 없음)이고, 쓰기는 operator만 한다.

카탈로그 CSV는 자체 요약 컬럼만 받는다. 알 수 없는 컬럼(표준 본문 가능성)은 파일째 거부한다.
"""

import csv
import io
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    CertificationTarget,
    Control,
    ControlCatalog,
    ControlMapping,
    PlatformAuditEvent,
    Profile,
    ProfileControl,
    TargetControl,
)
from app.errors import ApiError
from app.schemas.tracking import ProfilePublish
from app.services.authz import Principal, ensure_org_role, ensure_platform_role
from app.services.common import iso, not_found, sid

REQUIRED_COLUMNS = ("code", "group_code", "group_name_ko", "title_en", "title_ko", "level_type")
OPTIONAL_COLUMNS = (
    "parent_code",
    "component_scope",
    "sort_order",
    "summary_ko",
    "evidence_guide_ko",
    "verified",
)
ALLOWED_COLUMNS = frozenset(REQUIRED_COLUMNS + OPTIONAL_COLUMNS)
LEVEL_TYPES = ("SL", "ML", "none")
SCOPES = ("all", "SAR", "EDR", "HDR", "NDR")
MAX_ROWS = 5000


def ensure_reader(principal: Principal) -> None:
    """카탈로그·기준선 읽기: 회사 구성원(viewer 이상) 또는 플랫폼 계정."""
    if principal.kind == "platform":
        if not principal.platform_roles:
            raise ApiError(403, "forbidden", "플랫폼 권한이 부족합니다")
        return
    ensure_org_role(principal, "viewer")


def _control_row(c: Control, source: str, version: str) -> dict[str, Any]:
    return {
        "control_code": c.code,
        "catalog": source,
        "catalog_version": version,
        "parent_code": c.parent_code,
        "group_code": c.group_code,
        "group_name_ko": c.group_name_ko,
        "title_en": c.title_en,
        "title_ko": c.title_ko,
        "level_type": c.level_type,
        "component_scope": c.component_scope,
        "sort_order": c.sort_order,
        "verified": c.verified,
    }


def list_controls(
    session: Session,
    principal: Principal,
    source: str,
    *,
    group_code: str | None = None,
    component_scope: str | None = None,
    limit: int = 500,
    offset: int = 0,
) -> dict[str, Any]:
    ensure_reader(principal)
    stmt = (
        select(Control, ControlCatalog.source, ControlCatalog.version)
        .join(ControlCatalog, ControlCatalog.id == Control.catalog_id)
        .where(ControlCatalog.source == source)
    )
    if group_code:
        stmt = stmt.where(Control.group_code == group_code)
    if component_scope:
        stmt = stmt.where(Control.component_scope.in_(["all", component_scope]))
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.execute(
        stmt.order_by(Control.sort_order, Control.code).limit(limit).offset(offset)
    ).all()
    items = [_control_row(c, s, v) for c, s, v in rows]
    return {"catalog": source, "total": total, "items": items}


def get_control(
    session: Session, principal: Principal, control_code: str, catalog: str | None = None
) -> dict[str, Any]:
    """요구사항 상세: 자체 요약·증적 가이드·관련 요구사항·이 회사의 목표별 상태."""
    ensure_reader(principal)
    stmt = (
        select(Control, ControlCatalog.source, ControlCatalog.version)
        .join(ControlCatalog, ControlCatalog.id == Control.catalog_id)
        .where(Control.code == control_code)
    )
    if catalog:
        stmt = stmt.where(ControlCatalog.source == catalog)
    rows = session.execute(stmt.order_by(ControlCatalog.source, ControlCatalog.version)).all()
    if not rows:
        raise not_found("요구사항")
    if len({s for _, s, _ in rows}) > 1:
        raise ApiError(
            409, "ambiguous_code", "코드가 여러 카탈로그에 있습니다. catalog를 지정하세요"
        )
    control, source, version = rows[-1]  # 같은 소스의 가장 나중 버전
    data = _control_row(control, source, version)
    data["summary_ko"] = control.summary_ko
    data["evidence_guide_ko"] = control.evidence_guide_ko

    related: list[dict[str, Any]] = []
    other = Control.__table__.alias("other")
    cat = ControlCatalog.__table__.alias("ocat")
    for direction, mine, theirs in (
        ("to", ControlMapping.from_control_id, ControlMapping.to_control_id),
        ("from", ControlMapping.to_control_id, ControlMapping.from_control_id),
    ):
        q = (
            select(ControlMapping.relation, other.c.code, other.c.title_ko, cat.c.source)
            .join(other, other.c.id == theirs)
            .join(cat, cat.c.id == other.c.catalog_id)
            .where(mine == control.id, ControlMapping.status == "approved")
            .order_by(other.c.code)
        )
        for rel, code, title, src in session.execute(q):
            related.append(
                {
                    "control_code": code,
                    "catalog": src,
                    "title_ko": title,
                    "relation": rel,
                    "direction": direction,
                }
            )
    for child in session.scalars(
        select(Control)
        .where(Control.catalog_id == control.catalog_id, Control.parent_code == control.code)
        .order_by(Control.sort_order)
    ):
        related.append(
            {
                "control_code": child.code,
                "catalog": source,
                "title_ko": child.title_ko,
                "relation": "enhancement",
                "direction": "child",
            }
        )
    data["related_controls"] = related

    company: list[dict[str, Any]] = []
    if principal.kind == "member":  # RLS가 이 회사의 목표만 돌려준다
        q2 = (
            select(CertificationTarget.id, CertificationTarget.code, TargetControl)
            .join(TargetControl, TargetControl.target_id == CertificationTarget.id)
            .where(TargetControl.control_id == control.id)
            .order_by(CertificationTarget.code)
        )
        for tid, tcode, tc in session.execute(q2):
            company.append(
                {
                    "target_id": str(tid),
                    "target_code": tcode,
                    "target_control_id": str(tc.id),
                    "status": tc.status,
                    "applicable": tc.applicable,
                    "due_date": iso(tc.due_date),
                    "owner_member_id": sid(tc.owner_member_id),
                }
            )
    data["company_status"] = company
    return data


# ---------- 카탈로그 CSV (operator) ----------
def _platform_audit(
    session: Session, actor: Principal, action: str, object_type: str, object_id: str, payload: dict
) -> None:
    session.add(
        PlatformAuditEvent(
            actor_email=actor.subject,
            actor_role="operator",
            action=action,
            object_type=object_type,
            object_id=object_id,
            payload=payload,
        )
    )


def _parse_catalog_csv(content: bytes) -> list[tuple[int, dict[str, str]]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ApiError(400, "bad_request", "CSV는 UTF-8이어야 합니다") from None
    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip() for h in (reader.fieldnames or [])]
    reader.fieldnames = header
    unknown = [h for h in header if h not in ALLOWED_COLUMNS]
    if unknown:
        raise ApiError(
            400,
            "unknown_column",
            f"허용되지 않는 컬럼입니다(자체 요약 컬럼만 받습니다): {', '.join(unknown)}",
        )
    missing = [h for h in REQUIRED_COLUMNS if h not in header]
    if missing:
        raise ApiError(400, "missing_column", f"필수 컬럼이 없습니다: {', '.join(missing)}")
    rows = [(i, {k: (v or "").strip() for k, v in r.items() if k}) for i, r in enumerate(reader, 2)]
    if len(rows) > MAX_ROWS:
        raise ApiError(400, "bad_request", f"행이 너무 많습니다(최대 {MAX_ROWS})")
    return rows


def _validate_row(row: dict[str, str]) -> str | None:
    for col in ("code", "group_code", "group_name_ko", "title_en", "title_ko"):
        if not row.get(col):
            return f"{col} 값이 비어 있습니다"
    if row["level_type"] not in LEVEL_TYPES:
        return f"level_type은 {', '.join(LEVEL_TYPES)} 중 하나여야 합니다"
    if row.get("component_scope") and row["component_scope"] not in SCOPES:
        return f"component_scope는 {', '.join(SCOPES)} 중 하나여야 합니다"
    if row.get("sort_order") and not row["sort_order"].lstrip("-").isdigit():
        return "sort_order는 정수여야 합니다"
    if row.get("verified") and row["verified"].lower() not in ("true", "false"):
        return "verified는 true 또는 false여야 합니다"
    return None


def import_catalog(
    session: Session,
    principal: Principal,
    *,
    source: str,
    version: str,
    content: bytes,
    today: date,
) -> dict[str, Any]:
    """CSV를 (source, version) 카탈로그에 적재한다(같은 코드는 갱신). 틀린 행이 있으면 저장 없음."""
    ensure_platform_role(principal, "operator")
    source, version = source.strip(), version.strip()
    if not source or not version:
        raise ApiError(422, "validation_error", "source와 version이 필요합니다")
    rows = _parse_catalog_csv(content)
    errors = [f"행 {n}: {msg}" for n, r in rows if (msg := _validate_row(r))]
    seen: set[str] = set()
    for n, r in rows:
        if r["code"] in seen:
            errors.append(f"행 {n}: 파일 안에서 code가 중복됩니다")
        seen.add(r["code"])
    if errors:
        raise ApiError(422, "invalid_csv", "; ".join(errors[:10]))
    catalog = session.scalars(
        select(ControlCatalog).where(
            ControlCatalog.source == source, ControlCatalog.version == version
        )
    ).first()
    if catalog is None:
        catalog = ControlCatalog(source=source, version=version, published_at=today)
        session.add(catalog)
        session.flush()
    existing = {
        c.code: c for c in session.scalars(select(Control).where(Control.catalog_id == catalog.id))
    }
    created = updated = 0
    for n, r in rows:
        values = {
            "parent_code": r.get("parent_code") or None,
            "group_code": r["group_code"],
            "group_name_ko": r["group_name_ko"],
            "title_en": r["title_en"],
            "title_ko": r["title_ko"],
            "summary_ko": r.get("summary_ko") or None,
            "evidence_guide_ko": r.get("evidence_guide_ko") or None,
            "level_type": r["level_type"],
            "component_scope": r.get("component_scope") or "all",
            "sort_order": int(r["sort_order"]) if r.get("sort_order") else n,
            "verified": r.get("verified", "").lower() == "true",
        }
        ctrl = existing.get(r["code"])
        if ctrl is None:
            session.add(Control(catalog_id=catalog.id, code=r["code"], **values))
            created += 1
        else:
            for k, v in values.items():
                setattr(ctrl, k, v)
            updated += 1
    session.flush()
    _platform_audit(
        session,
        principal,
        "catalog.import",
        "control_catalog",
        str(catalog.id),
        {"source": source, "version": version, "created": created, "updated": updated},
    )
    return {
        "catalog": source,
        "version": version,
        "total": len(rows),
        "created": created,
        "updated": updated,
    }


# ---------- 기준선(profile) ----------
def _profile_view(p: Profile, count: int) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "name": p.name,
        "kind": p.kind,
        "standard": p.standard,
        "target_level": p.target_level,
        "version": p.version,
        "published_at": iso(p.published_at),
        "control_count": count,
    }


def _counts(session: Session) -> dict[UUID, int]:
    rows = session.execute(
        select(ProfileControl.profile_id, func.count()).group_by(ProfileControl.profile_id)
    )
    return {pid: n for pid, n in rows}


def list_profiles(session: Session, principal: Principal) -> dict[str, Any]:
    """회사 구성원은 게시된(published_at) 기준선만, operator는 초안 포함 전부."""
    ensure_reader(principal)
    stmt = select(Profile).order_by(Profile.standard, Profile.name, Profile.version)
    if principal.kind == "member" or "operator" not in principal.platform_roles:
        stmt = stmt.where(Profile.published_at.is_not(None))
    counts = _counts(session)
    return {"items": [_profile_view(p, counts.get(p.id, 0)) for p in session.scalars(stmt)]}


def get_profile(session: Session, principal: Principal, profile_id: UUID) -> dict[str, Any]:
    ensure_reader(principal)
    p = session.get(Profile, profile_id)
    operator = principal.kind == "platform" and "operator" in principal.platform_roles
    if p is None or (p.published_at is None and not operator):
        raise not_found("기준선")
    rows = session.execute(
        select(ProfileControl, Control.code, Control.group_code)
        .join(Control, Control.id == ProfileControl.control_id)
        .where(ProfileControl.profile_id == p.id)
        .order_by(Control.sort_order, Control.code)
    ).all()
    data = _profile_view(p, len(rows))
    data["items"] = [
        {
            "control_code": code,
            "group_code": group,
            "locked": pc.locked,
            "default_target_level": pc.default_target_level,
        }
        for pc, code, group in rows
    ]
    return data


def publish_profile(
    session: Session, principal: Principal, body: ProfilePublish, today: date
) -> dict[str, Any]:
    """새 기준선 버전을 만든다(operator). 이전 버전은 그대로. (name, version) 중복은 409."""
    ensure_platform_role(principal, "operator")
    if session.scalars(
        select(Profile).where(Profile.name == body.name, Profile.version == body.version)
    ).first():
        raise ApiError(409, "conflict", "같은 이름·버전의 기준선이 이미 있습니다")
    items: dict[UUID, tuple[bool, int | None]] = {}
    if body.source_profile_id is not None:
        if session.get(Profile, body.source_profile_id) is None:
            raise not_found("원본 기준선")
        for pc in session.scalars(
            select(ProfileControl).where(ProfileControl.profile_id == body.source_profile_id)
        ):
            items[pc.control_id] = (pc.locked, pc.default_target_level)
    if body.items:
        codes = [i.control_code for i in body.items]
        found = session.execute(
            select(Control.code, Control.id, ControlCatalog.published_at)
            .join(ControlCatalog, ControlCatalog.id == Control.catalog_id)
            .where(ControlCatalog.source == body.standard, Control.code.in_(codes))
            .order_by(ControlCatalog.published_at.desc().nulls_last())
        ).all()
        by_code: dict[str, UUID] = {}
        for code, cid, _ in found:
            by_code.setdefault(code, cid)
        missing = [c for c in codes if c not in by_code]
        if missing:
            raise ApiError(422, "unknown_control", f"카탈로그에 없는 코드: {', '.join(missing)}")
        for i in body.items:
            items[by_code[i.control_code]] = (i.locked, i.default_target_level)
    if not items:
        raise ApiError(
            422, "validation_error", "기준선 항목이 없습니다(items 또는 source_profile_id)"
        )
    profile = Profile(
        name=body.name,
        kind=body.kind,
        standard=body.standard,
        target_level=body.target_level,
        version=body.version,
        published_at=today if body.publish else None,
    )
    session.add(profile)
    session.flush()
    session.add_all(
        ProfileControl(
            profile_id=profile.id, control_id=cid, locked=locked, default_target_level=lvl
        )
        for cid, (locked, lvl) in items.items()
    )
    session.flush()
    _platform_audit(
        session,
        principal,
        "profile.publish",
        "profile",
        str(profile.id),
        {"name": body.name, "version": body.version, "controls": len(items)},
    )
    return _profile_view(profile, len(items))
