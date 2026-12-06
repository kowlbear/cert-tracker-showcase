"""제품 등록·조회·CSV 가져오기(스키마 v1, 행별 오류, 멱등 키)·CRA 제품 분류 판정(ADR-016)."""

import csv
import hashlib
import io
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import ImportBatch, ImportRow, Product
from app.errors import ApiError
from app.schemas.tracking import ProductCraClassSet, ProductCreate
from app.services.authz import Principal, ensure_org_role
from app.services.common import audit, iso, resolve_product, sid

CSV_REQUIRED = ("code", "name", "type")
CSV_OPTIONAL = ("component_type", "cra_class", "cra_class_basis", "notes")
CSV_COLUMNS = frozenset(CSV_REQUIRED + CSV_OPTIONAL)
TYPES = ("digital_product", "packaging", "process")
COMPONENTS = ("SAR", "EDR", "HDR", "NDR")
CRA_CLASSES = ("default", "important_1", "important_2", "critical")
MAX_ROWS = 2000


def _view(p: Product) -> dict[str, Any]:
    return {
        "product_id": str(p.id),
        "product_code": p.code,
        "name": p.name,
        "type": p.type,
        "component_type": p.component_type,
        "cra_class": p.cra_class,
        "cra_class_basis": p.cra_class_basis,
        "cra_class_decided_by": sid(p.cra_class_decided_by),
        "cra_class_decided_at": iso(p.cra_class_decided_at),
        "notes": p.notes,
    }


def _basis_required(cra_class: str | None, basis: str | None) -> str | None:
    """분류를 정하면 근거가 필요하다. 근거를 다듬어 돌려준다(미판정이면 None)."""
    if cra_class is None:
        return None
    text = (basis or "").strip()
    if not text:
        raise ApiError(
            422, "basis_required", "CRA 제품 분류를 정하려면 판정 근거를 입력해야 합니다"
        )
    return text


def list_products(session: Session, principal: Principal) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")
    rows = session.scalars(select(Product).order_by(Product.code))
    return {"items": [_view(p) for p in rows]}


def get_product(session: Session, principal: Principal, ref: str) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")
    return _view(resolve_product(session, ref))


def create_product(session: Session, principal: Principal, body: ProductCreate) -> dict[str, Any]:
    ensure_org_role(principal, "admin")
    code = body.code.strip()
    if session.scalars(select(Product).where(Product.code == code)).first():
        raise ApiError(409, "conflict", f"이미 있는 제품 코드입니다: {code}")
    basis = _basis_required(body.cra_class, body.cra_class_basis)
    decided = body.cra_class is not None
    product = Product(
        organization_id=principal.organization_id,
        code=code,
        name=body.name.strip(),
        type=body.type,
        component_type=body.component_type,
        cra_class=body.cra_class,
        cra_class_basis=basis,
        cra_class_decided_by=principal.member_id if decided else None,
        cra_class_decided_at=func.now() if decided else None,
        notes=body.notes,
    )
    session.add(product)
    session.flush()
    session.refresh(product)
    audit(
        session,
        principal,
        "product.create",
        "product",
        product.id,
        {"product_code": code, "cra_class": body.cra_class},
    )
    return _view(product)


def set_cra_class(
    session: Session, principal: Principal, ref: str, body: ProductCraClassSet
) -> dict[str, Any]:
    """CRA 제품 분류 판정(admin). 판정자·판정 시각을 남기고 이전 값과 함께 감사 로그에 기록한다."""
    ensure_org_role(principal, "admin")
    product = resolve_product(session, ref)
    basis = _basis_required(body.cra_class, body.basis)
    before = {"cra_class": product.cra_class, "basis": product.cra_class_basis}
    product.cra_class = body.cra_class
    product.cra_class_basis = basis
    product.cra_class_decided_by = principal.member_id if body.cra_class else None
    product.cra_class_decided_at = func.now() if body.cra_class else None
    session.flush()
    session.refresh(product)
    audit(
        session,
        principal,
        "product.cra_class",
        "product",
        product.id,
        {
            "product_code": product.code,
            "before": before,
            "after": {"cra_class": body.cra_class, "basis": basis},
        },
    )
    return _view(product)


def _row_error(row: dict[str, str], seen: set[str], existing: set[str]) -> str | None:
    code = row.get("code", "")
    if not code:
        return "code 값이 비어 있습니다"
    if not row.get("name"):
        return "name 값이 비어 있습니다"
    if row.get("type") not in TYPES:
        return f"type은 {', '.join(TYPES)} 중 하나여야 합니다"
    ct = row.get("component_type", "")
    if ct and ct not in COMPONENTS:
        return f"component_type은 {', '.join(COMPONENTS)} 중 하나여야 합니다"
    cc = row.get("cra_class", "")
    if cc and cc not in CRA_CLASSES:
        return f"cra_class는 {', '.join(CRA_CLASSES)} 중 하나여야 합니다"
    if cc and not row.get("cra_class_basis"):
        return "cra_class를 정하면 cra_class_basis(판정 근거)도 입력해야 합니다"
    if code in seen:
        return "파일 안에서 code가 중복됩니다"
    if code in existing:
        return "이미 등록된 제품 코드입니다"
    return None


def _report(batch: ImportBatch, rows: list[ImportRow], replayed: bool) -> dict[str, Any]:
    errors = [
        {"row_no": r.row_no, "code": r.payload.get("code", ""), "error": r.error}
        for r in rows
        if r.status == "error"
    ]
    return {
        "batch_id": str(batch.id),
        "idempotency_key": batch.idempotency_key,
        "schema": "v1",
        "status": batch.status,
        "total": batch.total,
        "created": sum(1 for r in rows if r.status == "ok"),
        "failed": batch.failed,
        "errors": errors,
        "replayed": replayed,
    }


def _stored_report(session: Session, batch: ImportBatch, replayed: bool) -> dict[str, Any]:
    rows = list(
        session.scalars(
            select(ImportRow).where(ImportRow.batch_id == batch.id).order_by(ImportRow.row_no)
        )
    )
    return _report(batch, rows, replayed)


def import_products(
    session: Session, principal: Principal, content: bytes, idempotency_key: str | None = None
) -> dict[str, Any]:
    """제품 CSV(스키마 v1). 유효한 행만 저장하고 틀린 행은 보고한다.

    멱등 키(없으면 파일 SHA-256)가 같으면 다시 적용하지 않고 처음 결과를 돌려준다.
    """
    ensure_org_role(principal, "admin")
    key = (idempotency_key or "").strip() or "sha256:" + hashlib.sha256(content).hexdigest()
    prior = session.scalars(select(ImportBatch).where(ImportBatch.idempotency_key == key)).first()
    if prior is not None:
        return _stored_report(session, prior, True)
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ApiError(400, "bad_request", "CSV는 UTF-8이어야 합니다") from None
    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip() for h in (reader.fieldnames or [])]
    reader.fieldnames = header
    unknown = [h for h in header if h not in CSV_COLUMNS]
    if unknown:
        raise ApiError(400, "unknown_column", f"스키마 v1에 없는 컬럼입니다: {', '.join(unknown)}")
    missing = [h for h in CSV_REQUIRED if h not in header]
    if missing:
        raise ApiError(400, "missing_column", f"필수 컬럼이 없습니다: {', '.join(missing)}")
    data = [(i, {k: (v or "").strip() for k, v in r.items() if k}) for i, r in enumerate(reader, 2)]
    if len(data) > MAX_ROWS:
        raise ApiError(400, "bad_request", f"행이 너무 많습니다(최대 {MAX_ROWS})")

    org_id = principal.organization_id
    batch = ImportBatch(
        organization_id=org_id, entity_type="product", source="csv", idempotency_key=key
    )
    try:
        with session.begin_nested():
            session.add(batch)
            session.flush()
    except IntegrityError:  # 같은 키가 동시에 들어온 경우: 먼저 끝난 배치 결과를 돌려준다
        prior = session.scalars(
            select(ImportBatch).where(ImportBatch.idempotency_key == key)
        ).first()
        if prior is None:
            raise
        return _stored_report(session, prior, True)

    existing = set(session.scalars(select(Product.code)))
    seen: set[str] = set()
    rows: list[ImportRow] = []
    for row_no, row in data:
        err = _row_error(row, seen, existing)
        rows.append(
            ImportRow(
                organization_id=org_id,
                batch_id=batch.id,
                row_no=row_no,
                payload=row,
                status="error" if err else "ok",
                error=err,
            )
        )
        if err:
            continue
        seen.add(row["code"])
        session.add(
            Product(
                organization_id=org_id,
                code=row["code"],
                name=row["name"],
                type=row["type"],
                component_type=row.get("component_type") or None,
                cra_class=row.get("cra_class") or None,
                # 분류가 없으면 근거도 두지 않는다(API 경로 _basis_required와 같게)
                cra_class_basis=(
                    (row.get("cra_class_basis") or None) if row.get("cra_class") else None
                ),
                cra_class_decided_by=principal.member_id if row.get("cra_class") else None,
                cra_class_decided_at=func.now() if row.get("cra_class") else None,
                notes=row.get("notes") or None,
            )
        )
    session.add_all(rows)
    failed = sum(1 for r in rows if r.status == "error")
    batch.total = len(rows)
    batch.failed = failed
    batch.status = "failed" if rows and failed == len(rows) else "applied"
    session.flush()
    audit(
        session,
        principal,
        "product.import",
        "import_batch",
        batch.id,
        {"total": len(rows), "failed": failed, "idempotency_key": key},
    )
    return _report(batch, rows, False)
