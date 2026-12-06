"""증적: 업로드(SHA-256·버전)·목록/검색·요구사항 연결(N:M)·제출/승인/반려.

트랜잭션과 Blob 순서: DB 행(·감사·outbox)을 먼저 flush하고 Blob 쓰기는 마지막에 한다.
 - Blob 쓰기가 실패하면 예외로 DB 트랜잭션이 통째로 롤백된다(남는 것 없음).
 - DB가 먼저 실패하면 Blob은 아직 쓰지 않았다.
 - 남는 위험은 Blob 쓰기 성공 뒤 커밋이 실패하는 경우뿐이다. 이때는 고아 Blob만 남고(경로가
   DB에 없으므로 어디서도 읽히지 않는다) 정리 작업으로 지운다.
진척 숫자는 여기서 계산하지 않는다(뷰가 읽는다). 승인 상태의 소스는 `approval_status`다.
"""

import hashlib
import re
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.adapters.storage import (
    BlobNotFound,
    Storage,
    StorageError,
    ensure_org_path,
    make_blob_path,
)
from app.db.models import (
    AuditEvent,
    CertificationTarget,
    Control,
    Evidence,
    EvidenceLink,
    EvidenceVersion,
    OutboxEvent,
    ReviewStep,
    TargetControl,
)
from app.errors import ApiError
from app.schemas.evidence import EvidenceMeta, LinkCreate, ReviewBody
from app.services.authz import Principal, ensure_org_role
from app.services.common import as_uuid, iso, not_found, resolve_target, sid


# ---------- 공용 ----------
def translate_db_error(exc: DBAPIError) -> ApiError | None:
    """DB 트리거 거부를 409로 바꾼다. 모르는 오류는 None(호출자가 다시 던진다)."""
    msg = str(exc.orig)
    if "self approval is not allowed" in msg:
        return ApiError(409, "self_approval_forbidden", "작성자는 자신의 증적을 승인할 수 없습니다")
    if "approved evidence_version is immutable" in msg:
        return ApiError(
            409, "approved_immutable", "승인된 버전은 바꿀 수 없습니다. 새 버전을 올려 주세요"
        )
    return None


# roadmap 8장 "이벤트 v1" 표의 이름. 표에 없는 이벤트는 감사 action 이름을 그대로 쓴다
OUTBOX_TYPE = {"evidence.submitted": "evidence.review_requested"}


def _record(
    session: Session,
    principal: Principal,
    action: str,
    ev: Evidence,
    version: int | None,
    payload: dict[str, Any],
) -> None:
    """audit_event와 outbox_event를 같은 트랜잭션에 추가한다(추가만, 수정·삭제 경로 없음).

    payload에는 member_id·업무 코드·ID만 넣는다(이름·이메일 없음).
    """
    body = {"evidence_code": ev.code, **payload}
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_kind="member",
            actor_member_id=principal.member_id,
            action=action,
            object_type="evidence",
            object_id=ev.id,
            object_version=version,
            payload=body,
        )
    )
    session.add(
        OutboxEvent(
            organization_id=principal.organization_id,
            type=OUTBOX_TYPE.get(action, action),
            payload={
                "evidence_id": str(ev.id),
                "version": version,
                "actor_member_id": str(principal.member_id),
                **body,
            },
        )
    )


def resolve_evidence(session: Session, ref: str | UUID) -> Evidence:
    """UUID 또는 업무 코드(EV-0008). 타사 증적은 RLS 때문에 없는 것과 같다(404)."""
    uid = as_uuid(ref)
    stmt = select(Evidence).where(Evidence.id == uid if uid else Evidence.code == ref)
    ev = session.scalars(stmt).first()
    if ev is None:
        raise not_found("증적")
    return ev


def _get_version(session: Session, version_id: UUID) -> tuple[EvidenceVersion, Evidence]:
    ver = session.get(EvidenceVersion, version_id)
    if ver is None:
        raise not_found("증적 버전")
    return ver, resolve_evidence(session, ver.evidence_id)


def _file_ext(name: str | None) -> str:
    """감사·outbox에는 원본 파일 이름 대신 확장자만 남긴다(수정 불가 로그에 개인정보 방지)."""
    base = re.split(r"[\/]", name or "")[-1]
    ext = base.rsplit(".", 1)[-1].lower() if "." in base else ""
    return ext if re.fullmatch(r"[a-z0-9]{1,10}", ext) else ""


SAFE_DOWNLOAD_TYPES = frozenset(
    {
        "application/pdf",
        "image/png",
        "image/jpeg",
        "text/plain",
        "text/csv",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-powerpoint",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/zip",
    }
)


def _read_file(data: bytes, max_bytes: int) -> str:
    if len(data) == 0:
        raise ApiError(422, "empty_file", "빈 파일은 올릴 수 없습니다")
    if len(data) > max_bytes:
        raise ApiError(413, "file_too_large", f"파일은 {max_bytes} 바이트 이하여야 합니다")
    return hashlib.sha256(data).hexdigest()


def _next_code(session: Session, org_id: UUID) -> str:
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"evidence-code:{org_id}"))))
    nums = session.scalars(select(Evidence.code).where(Evidence.code.op("~")(r"^EV-\d+$"))).all()
    n = max((int(c[3:]) for c in nums), default=0) + 1
    return f"EV-{n:04d}"


def _put_blob(storage: Storage, path: str, data: bytes, content_type: str) -> None:
    try:
        storage.put(path, data, content_type)
    except StorageError as exc:
        raise ApiError(503, "storage_unavailable", "파일 저장소에 쓰지 못했습니다") from exc


# ---------- 조회 ----------
def _status_of_current():
    return (
        select(EvidenceVersion.evidence_id, EvidenceVersion.approval_status, EvidenceVersion.id)
        .join(
            Evidence,
            and_(
                Evidence.id == EvidenceVersion.evidence_id,
                EvidenceVersion.version == Evidence.current_version,
            ),
        )
        .subquery()
    )


def _summaries(session: Session, where: list[Any], limit: int, offset: int, cur: Any = None):
    cur = cur if cur is not None else _status_of_current()
    link_count = (
        select(func.count())
        .select_from(EvidenceLink)
        .where(EvidenceLink.evidence_id == Evidence.id)
        .correlate(Evidence)
        .scalar_subquery()
    )
    approved_at = (
        select(func.max(ReviewStep.at))
        .where(ReviewStep.evidence_version_id == cur.c.id, ReviewStep.decision == "approved")
        .correlate(cur)
        .scalar_subquery()
    )
    stmt = (
        select(
            Evidence,
            cur.c.approval_status,
            approved_at.label("approved_at"),
            link_count.label("lc"),
        )
        .join(cur, cur.c.evidence_id == Evidence.id)
        .where(*where)
        .order_by(Evidence.code)
        .limit(limit)
        .offset(offset)
    )
    return [
        {
            "evidence_id": str(ev.id),
            "evidence_code": ev.code,
            "title": ev.title,
            "type": ev.type,
            "description": ev.description,
            "current_version": ev.current_version,
            "approval_status": status,
            "approved_at": iso(at),
            "link_count": lc,
            "expiry_date": iso(ev.expiry_date),
            "created_by": sid(ev.created_by),
        }
        for ev, status, at, lc in session.execute(stmt).all()
    ]


def _like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def list_evidence(
    session: Session,
    principal: Principal,
    *,
    q: str | None = None,
    status: str | None = None,
    type: str | None = None,
    target: str | None = None,
    control_code: str | None = None,
    approved_only: bool = False,
    limit: int = 50,
    offset: int = 0,
    group_code: str | None = None,
) -> dict[str, Any]:
    """목록·키워드 검색(제목·유형·설명·코드). `search_evidence` 도구가 같은 함수를 쓴다.

    group_code: 연결된 요구사항의 그룹(FR1·DM …)으로 좁힌다(코파일럿 gather 의 그룹 질문용).
    """
    ensure_org_role(principal, "viewer")
    limit = max(1, min(limit, 200))
    cur = _status_of_current()
    where: list[Any] = []
    if q and q.strip():
        pat = _like(q.strip())
        where.append(
            or_(
                Evidence.title.ilike(pat, escape="\\"),
                Evidence.description.ilike(pat, escape="\\"),
                Evidence.type.ilike(pat, escape="\\"),
                Evidence.code.ilike(pat, escape="\\"),
            )
        )
    if approved_only:
        status = "approved"
    if status:
        where.append(cur.c.approval_status == status)
    if type:
        where.append(Evidence.type == type)
    if target or control_code or group_code:
        sub = (
            select(EvidenceLink.evidence_id)
            .join(TargetControl, TargetControl.id == EvidenceLink.target_control_id)
            .join(Control, Control.id == TargetControl.control_id)
        )
        if target:
            sub = sub.where(TargetControl.target_id == resolve_target(session, target).id)
        if control_code:
            sub = sub.where(Control.code == control_code)
        if group_code:
            sub = sub.where(Control.group_code == group_code)
        where.append(Evidence.id.in_(sub))
    items = _summaries(session, where, limit, offset, cur)
    return {"items": items, "limit": limit, "offset": offset}


def _versions(session: Session, ev: Evidence) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(EvidenceVersion)
        .where(EvidenceVersion.evidence_id == ev.id)
        .order_by(EvidenceVersion.version)
    ).all()
    return [
        {
            "version_id": str(v.id),
            "version": v.version,
            "sha256": v.sha256,
            "uploaded_by": sid(v.uploaded_by),
            "uploaded_at": iso(v.uploaded_at),
            "approval_status": v.approval_status,
        }
        for v in rows
    ]


def get_evidence(session: Session, principal: Principal, ref: str | UUID) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")
    ev = resolve_evidence(session, ref)
    summary = _summaries(session, [Evidence.id == ev.id], 1, 0)[0]
    return {**summary, "versions": _versions(session, ev)}


def _link_rows(session: Session, where: list[Any]) -> list[dict[str, Any]]:
    stmt = (
        select(
            EvidenceLink,
            Evidence.code,
            Evidence.title,
            TargetControl,
            CertificationTarget.code,
            Control.code,
            Control.title_ko,
        )
        .join(Evidence, Evidence.id == EvidenceLink.evidence_id)
        .join(TargetControl, TargetControl.id == EvidenceLink.target_control_id)
        .join(CertificationTarget, CertificationTarget.id == TargetControl.target_id)
        .join(Control, Control.id == TargetControl.control_id)
        .where(*where)
        .order_by(CertificationTarget.code, Control.code)
    )
    return [
        {
            "evidence_id": str(lk.evidence_id),
            "evidence_code": ev_code,
            "evidence_title": ev_title,
            "target_control_id": str(tc.id),
            "target_id": str(tc.target_id),
            "target_code": t_code,
            "control_code": c_code,
            "control_title": c_title,
            "status": tc.status,
            "linked_by": sid(lk.linked_by),
            "linked_at": iso(lk.linked_at),
        }
        for lk, ev_code, ev_title, tc, t_code, c_code, c_title in session.execute(stmt).all()
    ]


def list_links(session: Session, principal: Principal, ref: str | UUID) -> dict[str, Any]:
    """증적 쪽에서 본 연결(`get_evidence_links` 도구 형태 + 업무 코드)."""
    ensure_org_role(principal, "viewer")
    ev = resolve_evidence(session, ref)
    summary = _summaries(session, [Evidence.id == ev.id], 1, 0)[0]
    return {
        "evidence_id": str(ev.id),
        "evidence_code": ev.code,
        "title": ev.title,
        "current_version": ev.current_version,
        "approval_status": summary["approval_status"],
        "links": _link_rows(session, [EvidenceLink.evidence_id == ev.id]),
    }


def list_evidence_for_target_control(
    session: Session, principal: Principal, target_control_id: UUID
) -> dict[str, Any]:
    """요구사항 쪽에서 본 연결(N:M의 반대편)."""
    ensure_org_role(principal, "viewer")
    if session.get(TargetControl, target_control_id) is None:
        raise not_found("요구사항")
    return {
        "target_control_id": str(target_control_id),
        "links": _link_rows(session, [EvidenceLink.target_control_id == target_control_id]),
    }


# ---------- 업로드 ----------
def create_evidence(
    session: Session,
    principal: Principal,
    storage: Storage,
    meta: EvidenceMeta,
    *,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    max_bytes: int,
) -> dict[str, Any]:
    ensure_org_role(principal, "editor")
    digest = _read_file(data, max_bytes)
    ctype = content_type or "application/octet-stream"
    org_id, member_id = principal.organization_id, principal.member_id
    ev = Evidence(
        organization_id=org_id,
        code=_next_code(session, org_id),
        title=meta.title.strip(),
        type=meta.type,
        description=meta.description,
        current_version=1,
        expiry_date=meta.expiry_date,
        created_by=member_id,
    )
    session.add(ev)
    try:
        session.flush()
    except IntegrityError as exc:
        raise ApiError(409, "conflict", "증적 코드가 충돌했습니다. 다시 시도해 주세요") from exc
    path = make_blob_path(org_id, ev.id, 1)
    ver = EvidenceVersion(
        organization_id=org_id,
        evidence_id=ev.id,
        version=1,
        blob_path=path,
        sha256=digest,
        uploaded_by=member_id,
        approval_status="draft",
    )
    session.add(ver)
    session.flush()
    _record(
        session,
        principal,
        "evidence.created",
        ev,
        1,
        {
            "version_id": str(ver.id),
            "sha256": digest,
            "size_bytes": len(data),
            "content_type": ctype,
            "file_ext": _file_ext(filename),
            "type": ev.type,
        },
    )
    session.flush()
    _put_blob(storage, path, data, ctype)  # 마지막 단계(위 근거 참고)
    return get_evidence(session, principal, ev.id)


def add_version(
    session: Session,
    principal: Principal,
    storage: Storage,
    ref: str | UUID,
    *,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    max_bytes: int,
) -> dict[str, Any]:
    """새 버전은 언제나 새 행·새 Blob이다. 기존(승인 포함) 버전의 파일·해시는 건드리지 않는다."""
    ensure_org_role(principal, "editor")
    digest = _read_file(data, max_bytes)
    ctype = content_type or "application/octet-stream"
    found = resolve_evidence(session, ref)
    ev = session.scalars(select(Evidence).where(Evidence.id == found.id).with_for_update()).one()
    last = session.scalar(
        select(func.max(EvidenceVersion.version)).where(EvidenceVersion.evidence_id == ev.id)
    )
    number = (last or 0) + 1
    path = make_blob_path(principal.organization_id, ev.id, number)
    ver = EvidenceVersion(
        organization_id=principal.organization_id,
        evidence_id=ev.id,
        version=number,
        blob_path=path,
        sha256=digest,
        uploaded_by=principal.member_id,
        approval_status="draft",
    )
    session.add(ver)
    ev.current_version = number
    try:
        session.flush()
    except IntegrityError as exc:
        raise ApiError(409, "conflict", "버전이 충돌했습니다. 다시 시도해 주세요") from exc
    _record(
        session,
        principal,
        "evidence.version_added",
        ev,
        number,
        {
            "version_id": str(ver.id),
            "sha256": digest,
            "size_bytes": len(data),
            "content_type": ctype,
            "file_ext": _file_ext(filename),
        },
    )
    session.flush()
    _put_blob(storage, path, data, ctype)
    return get_evidence(session, principal, ev.id)


def download_version(
    session: Session, principal: Principal, storage: Storage, version_id: UUID
) -> dict[str, Any]:
    """파일을 읽어 저장된 해시와 대조한다. 경로는 회사 접두어를 다시 확인한다."""
    ensure_org_role(principal, "viewer")
    ver, ev = _get_version(session, version_id)
    try:
        ensure_org_path(principal.organization_id, ver.blob_path)
        blob = storage.get(ver.blob_path)
    except BlobNotFound as exc:
        raise ApiError(404, "file_not_found", "저장된 파일을 찾을 수 없습니다") from exc
    except StorageError as exc:
        raise ApiError(503, "storage_unavailable", "파일 저장소에서 읽지 못했습니다") from exc
    if hashlib.sha256(blob.data).hexdigest() != ver.sha256.strip():
        raise ApiError(500, "integrity_mismatch", "저장된 파일의 해시가 기록과 다릅니다")
    mime = (blob.content_type or "").split(";")[0].strip().lower()
    return {
        "evidence_code": ev.code,
        "version": ver.version,
        "sha256": ver.sha256,
        "content_type": mime if mime in SAFE_DOWNLOAD_TYPES else "application/octet-stream",
        "data": blob.data,
    }


# ---------- 연결 ----------
def _resolve_target_controls(session: Session, body: LinkCreate) -> list[UUID]:
    ids: list[UUID] = list(dict.fromkeys(body.target_control_ids))
    if body.control_codes:
        if not body.target:
            raise ApiError(422, "validation_error", "control_codes를 쓰려면 target이 필요합니다")
        target = resolve_target(session, body.target)
        rows = session.execute(
            select(Control.code, TargetControl.id)
            .join(TargetControl, TargetControl.control_id == Control.id)
            .where(TargetControl.target_id == target.id, Control.code.in_(body.control_codes))
        ).all()
        found = {code: tcid for code, tcid in rows}
        missing = [c for c in body.control_codes if c not in found]
        if missing:
            raise not_found(f"요구사항 {', '.join(missing)}")
        ids += [found[c] for c in dict.fromkeys(body.control_codes) if found[c] not in ids]
    if not ids:
        raise ApiError(422, "validation_error", "연결할 요구사항을 지정해야 합니다")
    for tcid in ids:
        if session.get(TargetControl, tcid) is None:  # 타사 요구사항은 RLS로 보이지 않는다
            raise not_found("요구사항")
    return ids


def _tc_codes(session: Session, tc_id: UUID) -> dict[str, Any]:
    row = session.execute(
        select(CertificationTarget.code, Control.code)
        .select_from(TargetControl)
        .join(CertificationTarget, CertificationTarget.id == TargetControl.target_id)
        .join(Control, Control.id == TargetControl.control_id)
        .where(TargetControl.id == tc_id)
    ).one()
    return {"target_control_id": str(tc_id), "target_code": row[0], "control_code": row[1]}


def link_evidence(
    session: Session,
    principal: Principal,
    ref: str | UUID,
    body: LinkCreate,
    *,
    source: str = "user",
    audit_extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """이미 있는 연결은 건너뛴다(멱등). 새 연결만 감사·outbox에 남긴다.

    source 는 연결 출처(user | copilot_proposal), audit_extra 는 감사 payload 에 더할 값(M9).
    """
    ensure_org_role(principal, "editor")
    ev = resolve_evidence(session, ref)
    ids = _resolve_target_controls(session, body)
    existing = set(
        session.scalars(
            select(EvidenceLink.target_control_id).where(EvidenceLink.evidence_id == ev.id)
        ).all()
    )
    for tcid in ids:
        if tcid in existing:
            continue
        session.add(
            EvidenceLink(
                organization_id=principal.organization_id,
                evidence_id=ev.id,
                target_control_id=tcid,
                linked_by=principal.member_id,
                source=source,
            )
        )
        _record(
            session,
            principal,
            "evidence.linked",
            ev,
            ev.current_version,
            {**_tc_codes(session, tcid), **(audit_extra or {})},
        )
    session.flush()
    return list_links(session, principal, ev.id)


def unlink_evidence(
    session: Session, principal: Principal, ref: str | UUID, target_control_ids: list[UUID]
) -> dict[str, Any]:
    ensure_org_role(principal, "editor")
    ev = resolve_evidence(session, ref)
    if not target_control_ids:
        raise ApiError(422, "validation_error", "해제할 요구사항을 지정해야 합니다")
    for tcid in dict.fromkeys(target_control_ids):
        link = session.scalars(
            select(EvidenceLink).where(
                EvidenceLink.evidence_id == ev.id, EvidenceLink.target_control_id == tcid
            )
        ).first()
        if link is None:
            raise not_found("연결")
        payload = _tc_codes(session, tcid)
        session.delete(link)
        _record(session, principal, "evidence.unlinked", ev, ev.current_version, payload)
    session.flush()
    return list_links(session, principal, ev.id)


# ---------- 검토 ----------
_STEP = {
    "submit": ("submit", "submitted", "pending", {"draft", "rejected"}),
    "approve": ("approve", "approved", "approved", {"pending"}),
    "reject": ("approve", "rejected", "rejected", {"pending"}),
}


def review(
    session: Session, principal: Principal, version_id: UUID, body: ReviewBody
) -> dict[str, Any]:
    """제출·승인·반려. 승인·반려는 editor 이상, 작성자 본인 승인은 DB 트리거가 거부한다.

    앱은 트리거를 건너뛰지 않는다: review_step을 그대로 넣고, 트리거 오류를 409로 바꾼다.
    """
    ensure_org_role(principal, "editor")
    ver, ev = _get_version(session, version_id)
    stage, decision, new_status, allowed = _STEP[body.action]
    comment = (body.comment or "").strip() or None
    if body.action == "reject" and not comment:
        raise ApiError(422, "comment_required", "반려 사유를 입력해야 합니다")
    if ver.version != ev.current_version:
        raise ApiError(409, "not_current_version", "최신 버전만 검토할 수 있습니다")
    if ver.approval_status not in allowed:
        raise ApiError(
            409,
            "invalid_transition",
            f"현재 상태({ver.approval_status})에서는 {body.action}할 수 없습니다",
        )
    try:
        with session.begin_nested():
            session.add(
                ReviewStep(
                    organization_id=principal.organization_id,
                    evidence_version_id=ver.id,
                    stage=stage,
                    actor_member_id=principal.member_id,
                    decision=decision,
                    comment=comment,
                )
            )
            session.flush()
            ver.approval_status = new_status
            session.flush()
    except DBAPIError as exc:
        mapped = translate_db_error(exc)
        if mapped is None:
            raise
        raise mapped from exc
    _record(
        session,
        principal,
        f"evidence.{decision}",
        ev,
        ver.version,
        {"stage": stage, "version_id": str(ver.id), "comment": comment},
    )
    session.flush()
    return {
        "evidence_id": str(ev.id),
        "evidence_code": ev.code,
        "version_id": str(ver.id),
        "version": ver.version,
        "approval_status": ver.approval_status,
        "reviewed_by": str(principal.member_id),
        "comment": comment,
    }
