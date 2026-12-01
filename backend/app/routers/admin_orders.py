import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.security import require_admin
from app.models.entities import Order, User
from app.schemas.schemas import AdminOrderCreate, AdminOrderUpdate, OrderApproveRequest, OrderOut
from app.services.audit_service import log_audit
from app.services.order_service import approve_order, create_order, serialize_order

router = APIRouter(prefix="/api/v1/admin/orders", tags=["Admin - Orders & Payments"])


@router.get("")
def list_orders(
    q: str = "",
    order_status: str | None = Query(default=None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(Order)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(func.lower(Order.order_code).like(like))
    if order_status:
        stmt = stmt.where(Order.status == order_status)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.options(selectinload(Order.user), selectinload(Order.plan), selectinload(Order.coupon), selectinload(Order.license_key))
        .order_by(Order.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {"items": [serialize_order(o) for o in rows], "total": total, "page": page, "page_size": page_size}


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def admin_create_order(
    payload: AdminOrderCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target_user = db.get(User, payload.user_id)
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy user")

    order = create_order(
        db,
        user=target_user,
        plan_id=payload.plan_id,
        coupon_code=payload.coupon_code,
        payment_method=payload.payment_method,
        note=payload.note,
    )
    if payload.status == "paid" and order.status != "paid":
        order = approve_order(db, order=order, actor=admin, transaction_ref=payload.transaction_ref or "ADMIN-CREATE")
    return serialize_order(order)


@router.patch("/{order_id}", response_model=OrderOut)
def update_order(
    order_id: uuid.UUID,
    payload: AdminOrderUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.user), selectinload(Order.plan), selectinload(Order.coupon), selectinload(Order.license_key))
        .where(Order.id == order_id)
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đơn hàng")

    if payload.status == "paid" and order.status != "paid":
        order = approve_order(
            db,
            order=order,
            actor=admin,
            transaction_ref=payload.transaction_ref or "",
            note=payload.note or "",
        )
        return serialize_order(order)

    if payload.status is not None:
        order.status = payload.status
    if payload.transaction_ref is not None:
        order.transaction_ref = payload.transaction_ref
    if payload.note is not None:
        order.note = payload.note

    log_audit(db, actor=admin, action="admin.order.update", target_type="order", target_id=str(order.id), detail={"status": order.status})
    db.commit()
    db.refresh(order)
    return serialize_order(order)


@router.post("/{order_id}/approve", response_model=OrderOut)
def approve_order_endpoint(
    order_id: uuid.UUID,
    payload: OrderApproveRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.user), selectinload(Order.plan), selectinload(Order.coupon), selectinload(Order.license_key))
        .where(Order.id == order_id)
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đơn hàng")

    approved = approve_order(db, order=order, actor=admin, transaction_ref=payload.transaction_ref, note=payload.note)
    return serialize_order(approved)


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.user), selectinload(Order.plan), selectinload(Order.coupon), selectinload(Order.license_key))
        .where(Order.id == order_id)
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đơn hàng")
    if order.status == "paid":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Đơn đã thanh toán, hãy chuyển trạng thái sang refunded")
    order.status = "cancelled"
    log_audit(db, actor=admin, action="admin.order.cancel", target_type="order", target_id=str(order.id), detail={"order_code": order.order_code})
    db.commit()
    db.refresh(order)
    return serialize_order(order)


@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_order(
    order_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đơn hàng")
    code = order.order_code
    db.delete(order)
    log_audit(db, actor=admin, action="admin.order.delete", target_type="order", target_id=str(order_id), detail={"order_code": code})
    db.commit()
