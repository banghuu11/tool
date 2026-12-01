import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_admin
from app.models.entities import Coupon, User
from app.schemas.schemas import CouponCreate, CouponOut, CouponUpdate
from app.services.audit_service import log_audit

router = APIRouter(prefix="/api/v1/admin/coupons", tags=["Admin - Coupons"])


@router.get("")
def list_coupons(
    q: str = "",
    is_active: bool | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(Coupon)
    if q.strip():
        stmt = stmt.where(func.lower(Coupon.code).like(f"%{q.strip().lower()}%"))
    if is_active is not None:
        stmt = stmt.where(Coupon.is_active.is_(is_active))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Coupon.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [CouponOut.model_validate(c) for c in rows], "total": total, "page": page, "page_size": page_size}


@router.post("", response_model=CouponOut, status_code=status.HTTP_201_CREATED)
def create_coupon(
    payload: CouponCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    code = payload.code.strip().upper()
    if db.scalar(select(Coupon.id).where(Coupon.code == code)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Mã giảm giá đã tồn tại")
    if payload.discount_type == "percent" and payload.discount_value > 100:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Giảm giá theo % tối đa 100")

    coupon = Coupon(
        code=code,
        discount_type=payload.discount_type,
        discount_value=payload.discount_value,
        min_order_vnd=payload.min_order_vnd,
        max_discount_vnd=payload.max_discount_vnd,
        max_uses=payload.max_uses,
        starts_at=payload.starts_at,
        expires_at=payload.expires_at,
        is_active=payload.is_active,
    )
    db.add(coupon)
    db.flush()
    log_audit(db, actor=admin, action="admin.coupon.create", target_type="coupon", target_id=str(coupon.id), detail={"code": code})
    db.commit()
    db.refresh(coupon)
    return CouponOut.model_validate(coupon)


@router.patch("/{coupon_id}", response_model=CouponOut)
def update_coupon(
    coupon_id: uuid.UUID,
    payload: CouponUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    coupon = db.get(Coupon, coupon_id)
    if not coupon:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy mã giảm giá")

    next_type = payload.discount_type or coupon.discount_type
    next_val = payload.discount_value if payload.discount_value is not None else coupon.discount_value
    if next_type == "percent" and next_val > 100:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Giảm giá theo % tối đa 100")

    for field in ("discount_type", "discount_value", "min_order_vnd", "max_discount_vnd", "max_uses", "starts_at", "expires_at", "is_active"):
        val = getattr(payload, field)
        if val is not None or field in payload.model_fields_set:
            setattr(coupon, field, val)

    log_audit(db, actor=admin, action="admin.coupon.update", target_type="coupon", target_id=str(coupon.id), detail={"code": coupon.code})
    db.commit()
    db.refresh(coupon)
    return CouponOut.model_validate(coupon)


@router.delete("/{coupon_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_coupon(
    coupon_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    coupon = db.get(Coupon, coupon_id)
    if not coupon:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy mã giảm giá")
    code = coupon.code
    db.delete(coupon)
    log_audit(db, actor=admin, action="admin.coupon.delete", target_type="coupon", target_id=str(coupon_id), detail={"code": code})
    db.commit()
