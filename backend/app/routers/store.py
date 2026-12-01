from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.entities import Order, Plan, User
from app.schemas.schemas import (
    CouponPreviewOut,
    CouponPreviewRequest,
    OrderCreateRequest,
    OrderOut,
    PaymentWebhookRequest,
    PlanOut,
)
from app.services.coupon_service import validate_and_calculate_coupon
from app.services.order_service import approve_order, create_order, serialize_order

router = APIRouter(prefix="/api/v1", tags=["Store & Billing"])


@router.get("/plans", response_model=list[PlanOut])
def list_active_plans(db: Session = Depends(get_db)):
    plans = db.scalars(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.price_vnd.asc())).all()
    return [PlanOut.model_validate(p) for p in plans]


@router.post("/coupons/preview", response_model=CouponPreviewOut)
def preview_coupon(
    payload: CouponPreviewRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = db.get(Plan, payload.plan_id)
    if not plan or not plan.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy gói dịch vụ")
    try:
        coupon, discount, final_amount = validate_and_calculate_coupon(db, payload.coupon_code, plan.price_vnd)
        return CouponPreviewOut(
            valid=True,
            coupon_code=coupon.code,
            original_amount=plan.price_vnd,
            discount_amount=discount,
            final_amount=final_amount,
            message=f"Áp dụng mã {coupon.code} thành công (-{discount:,}đ)",
        )
    except HTTPException as exc:
        return CouponPreviewOut(
            valid=False,
            coupon_code=payload.coupon_code.strip().upper(),
            original_amount=plan.price_vnd,
            discount_amount=0,
            final_amount=plan.price_vnd,
            message=str(exc.detail),
        )


@router.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def place_order(
    payload: OrderCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = create_order(
        db,
        user=user,
        plan_id=payload.plan_id,
        coupon_code=payload.coupon_code,
        payment_method=payload.payment_method,
        note=payload.note,
    )
    return serialize_order(order)


@router.get("/orders/my", response_model=list[OrderOut])
def my_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Order)
        .options(selectinload(Order.user), selectinload(Order.plan), selectinload(Order.coupon), selectinload(Order.license_key))
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
    ).all()
    return [serialize_order(o) for o in rows]


@router.post("/webhooks/payment", response_model=OrderOut)
def payment_webhook(
    payload: PaymentWebhookRequest,
    x_webhook_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    if not x_webhook_secret or x_webhook_secret != settings.PAYMENT_WEBHOOK_SECRET:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook secret không hợp lệ")

    order = db.scalar(
        select(Order)
        .options(selectinload(Order.user), selectinload(Order.plan), selectinload(Order.coupon), selectinload(Order.license_key))
        .where(Order.order_code == payload.order_code.strip().upper())
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đơn hàng")
    if payload.amount < order.final_amount:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Số tiền thanh toán chưa đủ")

    approved = approve_order(db, order=order, actor=None, transaction_ref=payload.transaction_ref or "WEBHOOK")
    return serialize_order(approved)
