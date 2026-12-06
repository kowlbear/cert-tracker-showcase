from typing import Any

from fastapi import APIRouter, Depends, File, Header, UploadFile
from sqlalchemy.orm import Session

from app.deps import org_db, require_role
from app.errors import ApiError
from app.schemas.tracking import ProductCraClassSet, ProductCreate
from app.services import product_service
from app.services.authz import Principal

router = APIRouter(prefix="/api/v1", tags=["products"])
MAX_CSV_BYTES = 5 * 1024 * 1024


@router.get("/products")
def list_products(
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return product_service.list_products(session, principal)


@router.post("/products", status_code=201)
def create_product(
    body: ProductCreate,
    principal: Principal = Depends(require_role("admin")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return product_service.create_product(session, principal, body)


@router.post("/products/import")
async def import_products(
    file: UploadFile = File(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: Principal = Depends(require_role("admin")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    content = await file.read(MAX_CSV_BYTES + 1)
    if len(content) > MAX_CSV_BYTES:
        raise ApiError(400, "bad_request", "파일이 너무 큽니다(최대 5MB)")
    return product_service.import_products(session, principal, content, idempotency_key)


@router.get("/products/{ref}")
def get_product(
    ref: str,
    principal: Principal = Depends(require_role("viewer")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return product_service.get_product(session, principal, ref)


@router.put("/products/{ref}/cra-class")
def set_product_cra_class(
    ref: str,
    body: ProductCraClassSet,
    principal: Principal = Depends(require_role("admin")),
    session: Session = Depends(org_db, scope="function"),
) -> dict[str, Any]:
    return product_service.set_cra_class(session, principal, ref, body)
