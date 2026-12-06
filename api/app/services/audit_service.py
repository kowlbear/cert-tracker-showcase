"""감사 로그 조회·CSV 내보내기·해시 체인 검증, 승인 이력.

- 감사 로그 전체(조회·내보내기·검증)는 admin, 자기 회사만(RLS + 명시 조건).
- 승인 이력(누가·언제·어떤 버전을 승인했는지)은 회사 구성원 누구나(AC-EVD-03-3).
- 사람은 member_id로만 표기한다(이름·이메일로 바꾸는 것은 미정, 화면 단계의 결정).
- audit_event는 읽기만 한다. 수정·삭제 경로는 없다(DB 트리거도 막는다).
"""

import csv
import io
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import case, func, select, text
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, Evidence, EvidenceVersion, ReviewStep
from app.errors import ApiError
from app.services.authz import Principal, ensure_org_role
from app.services.common import as_uuid, iso, not_found, sid
from app.services.evidence_service import resolve_evidence

# audit_event_chain() 트리거와 같은 입력 순서. at::text는 UTC에서 계산한다.
# 깊이는 전체 행 수(:total)로 막아 순환이 있어도 끝난다. 같은 행이 두 경로로 닿아도 한 번만 센다.
CHAIN_SQL = text(
    """
WITH RECURSIVE chain AS (
    SELECT a.*, 1 AS n FROM audit_event a WHERE a.organization_id = :org AND a.hash_prev IS NULL
    UNION ALL
    SELECT b.*, c.n + 1 FROM audit_event b JOIN chain c
      ON b.hash_prev = c.hash AND b.organization_id = :org
    WHERE c.n < :total
)
SELECT DISTINCT ON (id) n, id, hash,
       encode(sha256(convert_to(
         coalesce(hash_prev,'') || '|' || organization_id::text || '|' || actor_kind || '|' ||
         coalesce(actor_member_id::text,'') || '|' || action || '|' || object_type || '|' ||
         coalesce(object_id::text,'') || '|' || coalesce(object_version::text,'') || '|' ||
         payload::text || '|' || at::text, 'UTF8')), 'hex') AS expect
  FROM chain ORDER BY id, n
"""
)
SHAPE_SQL = text(
    """
SELECT (SELECT count(*) FROM audit_event WHERE organization_id = :org) AS total,
       (SELECT count(*) FROM audit_event
         WHERE organization_id = :org AND hash_prev IS NULL) AS heads,
       (SELECT count(*) FROM (
           SELECT hash_prev FROM audit_event
            WHERE organization_id = :org AND hash_prev IS NOT NULL
            GROUP BY hash_prev HAVING count(*) > 1) f) AS forks
"""
)


def summarize_chain(
    total: int,
    rows: list[dict[str, Any]],
    heads: int | None = None,
    forks: int = 0,
) -> dict[str, Any]:
    """체인 행(id, hash, expect)과 모양(머리 수·분기 수)으로 결과를 만든다. 순수 함수.

    감지하는 것:
    - bad: 저장된 해시와 다시 계산한 해시가 다른 행(내용 변조)
    - unlinked: 머리에서 hash_prev로 닿지 않는 행 수(중간 삭제·끼워 넣기)
    - heads: hash_prev가 NULL인 행 수. 로그가 있으면 정확히 1이어야 한다
    - forks: 같은 hash_prev를 가진 행이 둘 이상인 지점 수(체인 분기)
    마지막 행을 지우는 꼬리 절단은 체인만으로는 알 수 없다(외부 앵커 필요, 이후 단계).
    """
    if heads is None:
        heads = 1 if total else 0
    bad_ids = [r["id"] for r in rows if r["hash"] != r["expect"]]
    unlinked = total - len(rows)
    shape_ok = heads == (1 if total else 0) and forks == 0
    return {
        "valid": not bad_ids and unlinked == 0 and shape_ok,
        "total": total,
        "linked": len(rows),
        "bad": len(bad_ids),
        "unlinked": unlinked,
        "heads": heads,
        "forks": forks,
        "first_bad_id": bad_ids[0] if bad_ids else None,
        "bad_ids": bad_ids[:50],
    }


def verify_chain(session: Session, principal: Principal) -> dict[str, Any]:
    ensure_org_role(principal, "admin")
    org = str(principal.organization_id)
    session.execute(text("SELECT set_config('timezone', 'UTC', true)"))
    shape = session.execute(SHAPE_SQL, {"org": org}).one()
    rows = [
        dict(r._mapping)
        for r in session.execute(CHAIN_SQL, {"org": org, "total": int(shape.total)})
    ]
    result = summarize_chain(int(shape.total), rows, int(shape.heads), int(shape.forks))
    result["timezone"] = "UTC"
    result["verified_at"] = datetime.now(UTC).isoformat()
    return result


def _event(ev: AuditEvent, evidence_code: str | None) -> dict[str, Any]:
    return {
        "id": ev.id,
        "at": iso(ev.at.astimezone(UTC)),
        "actor_kind": ev.actor_kind,
        "actor_member_id": sid(ev.actor_member_id),
        "action": ev.action,
        "object_type": ev.object_type,
        "object_id": sid(ev.object_id),
        "object_code": evidence_code,
        "object_version": ev.object_version,
        "payload": ev.payload,
        "hash_prev": ev.hash_prev,
        "hash": ev.hash,
    }


def _object_id(session: Session, object_type: str | None, ref: str | None) -> UUID | None:
    if not ref:
        return None
    if as_uuid(ref) is None and (object_type == "evidence" or ref.startswith("EV-")):
        return resolve_evidence(session, ref).id  # EV-0008 같은 업무 코드
    uid = as_uuid(ref)
    if uid is None:
        raise ApiError(422, "validation_error", "object_id는 UUID 또는 증적 코드여야 합니다")
    return uid


def _query(
    session: Session,
    principal: Principal,
    *,
    object_type: str | None,
    object_id: str | None,
    action: str | None,
    since: datetime | None,
    until: datetime | None,
    limit: int,
    offset: int,
):
    where: list[Any] = [AuditEvent.organization_id == principal.organization_id]
    if object_type:
        where.append(AuditEvent.object_type == object_type)
    oid = _object_id(session, object_type, object_id)
    if oid:
        where.append(AuditEvent.object_id == oid)
    if action:
        if action.endswith("."):
            where.append(AuditEvent.action.startswith(action))
        else:
            where.append(AuditEvent.action == action)
    if since:
        where.append(AuditEvent.at >= since)
    if until:
        where.append(AuditEvent.at < until)
    stmt = (
        select(AuditEvent, Evidence.code)
        .outerjoin(
            Evidence,
            (Evidence.id == AuditEvent.object_id) & (AuditEvent.object_type == "evidence"),
        )
        .where(*where)
        .order_by(AuditEvent.id)
        .limit(limit)
        .offset(offset)
    )
    return [_event(ev, code) for ev, code in session.execute(stmt).all()]


def list_audit(
    session: Session,
    principal: Principal,
    *,
    object_type: str | None = None,
    object_id: str | None = None,
    action: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    ensure_org_role(principal, "admin")
    limit = max(1, min(limit, 1000))
    items = _query(
        session,
        principal,
        object_type=object_type,
        object_id=object_id,
        action=action,
        since=since,
        until=until,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "limit": limit, "offset": offset}


_CSV_COLUMNS = [
    "id",
    "at_utc",
    "actor_kind",
    "actor_member_id",
    "action",
    "object_type",
    "object_id",
    "object_code",
    "object_version",
    "hash_prev",
    "hash",
    "payload_json",
]


def _csv_cell(value: Any) -> str:
    """스프레드시트 수식 주입을 막는다(=,+,-,@ 로 시작하는 문자열 앞에 ' 를 붙인다)."""
    s = "" if value is None else str(value)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def _to_csv(columns: list[str], rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_csv_cell(row.get(c)) for c in columns])
    return buf.getvalue()


def export_audit_csv(
    session: Session,
    principal: Principal,
    *,
    object_type: str | None = None,
    object_id: str | None = None,
    action: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> str:
    """사람은 member_id로만 적는다. 이름·이메일 치환 여부는 결정 대기."""
    ensure_org_role(principal, "admin")
    items = _query(
        session,
        principal,
        object_type=object_type,
        object_id=object_id,
        action=action,
        since=since,
        until=until,
        limit=50000,
        offset=0,
    )
    rows = [
        {**i, "at_utc": i["at"], "payload_json": json.dumps(i["payload"], ensure_ascii=False)}
        for i in items
    ]
    return _to_csv(_CSV_COLUMNS, rows)


# ---------- 승인 이력 ----------
APPROVAL_COLUMNS = [
    "evidence_code",
    "version",
    "version_id",
    "stage",
    "decision",
    "actor_member_id",
    "uploaded_by",
    "comment",
    "at_utc",
]


def approval_history(
    session: Session,
    principal: Principal,
    *,
    evidence: str | None = None,
    decision: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> dict[str, Any]:
    """누가·언제·어떤 버전을 제출/승인/반려했는지. 회사 구성원 누구나 볼 수 있다."""
    ensure_org_role(principal, "viewer")
    limit = max(1, min(limit, 5000))
    stmt = (
        select(ReviewStep, EvidenceVersion, Evidence)
        .join(EvidenceVersion, EvidenceVersion.id == ReviewStep.evidence_version_id)
        .join(Evidence, Evidence.id == EvidenceVersion.evidence_id)
        .order_by(
            ReviewStep.at,
            Evidence.code,
            EvidenceVersion.version,
            case((ReviewStep.stage == "submit", 0), else_=1),
        )
        .limit(limit)
        .offset(offset)
    )
    if evidence:
        stmt = stmt.where(Evidence.id == resolve_evidence(session, evidence).id)
    if decision:
        stmt = stmt.where(ReviewStep.decision == decision)
    items = [
        {
            "evidence_id": str(ev.id),
            "evidence_code": ev.code,
            "version": ver.version,
            "version_id": str(ver.id),
            "stage": rs.stage,
            "decision": rs.decision,
            "actor_member_id": str(rs.actor_member_id),
            "uploaded_by": str(ver.uploaded_by),
            "comment": rs.comment,
            "at": iso(rs.at.astimezone(UTC)),
        }
        for rs, ver, ev in session.execute(stmt).all()
    ]
    return {"items": items, "limit": limit, "offset": offset}


def export_approval_history_csv(
    session: Session,
    principal: Principal,
    *,
    evidence: str | None = None,
    decision: str | None = None,
) -> str:
    data = approval_history(session, principal, evidence=evidence, decision=decision, limit=5000)
    rows = [{**i, "at_utc": i["at"]} for i in data["items"]]
    return _to_csv(APPROVAL_COLUMNS, rows)


# ---------- 코파일럿 도구용 ----------
def get_audit_trail(
    session: Session,
    principal: Principal,
    object_type: str,
    object_id: str,
    limit: int = 20,
) -> dict[str, Any]:
    """증적 또는 요구사항의 제출·승인·변경 이력을 시간순으로. 사람은 `{{member:UUID}}` 토큰."""
    ensure_org_role(principal, "viewer")
    if object_type not in ("evidence", "target_control"):
        raise ApiError(422, "validation_error", "object_type은 evidence 또는 target_control")
    oid = _object_id(session, object_type, object_id)
    if oid is None:
        raise not_found("대상")
    stmt = (
        select(AuditEvent)
        .where(
            AuditEvent.organization_id == principal.organization_id,
            AuditEvent.object_type == object_type,
            AuditEvent.object_id == oid,
        )
        .order_by(AuditEvent.id.desc())
        .limit(max(1, min(limit, 50)))
    )
    events = [
        {
            "at": iso(e.at.astimezone(UTC)),
            "actor": f"{{{{member:{e.actor_member_id}}}}}" if e.actor_member_id else None,
            "action": e.action,
            "object_version": e.object_version,
            "comment": (e.payload or {}).get("comment"),
        }
        for e in session.scalars(stmt).all()
    ]
    events.reverse()
    return {"object_type": object_type, "object_id": str(oid), "events": events}


def count_audit_trail(
    session: Session, principal: Principal, object_type: str, object_id: UUID
) -> int:
    """get_audit_trail 과 같은 조건의 전체 건수(코파일럿 도구의 잘림 표시용)."""
    ensure_org_role(principal, "viewer")
    return (
        session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.organization_id == principal.organization_id,
                AuditEvent.object_type == object_type,
                AuditEvent.object_id == object_id,
            )
        )
        or 0
    )
