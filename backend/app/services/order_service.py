from datetime import datetime, timezone
import secrets
from urllib.parse import quote

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models.entities import Coupon, LicenseKey, Order, Plan, User
from app.schemas.schemas import OrderOut
from app.services.audit_service import log_audit
from app.services.coupon_service import validate_and_calculate_coupon
from app.services.license_service import create_license_key


def generate_order_code(db: Session) -> str:
    for _ in range(20):
        code = "DH" + secrets.token_hex(4).upper()
        if not db.scalar(select(Order.id).where(Order.order_code == code)):
            return code
    raise HTTPException(status_code=500, detail="Không thể sinh mã đơn hàng")


def build_vietqr_url(order_code: str, amount: int) -> str:
    s = get_settings()
    if amount <= 0 or not s.VIETQR_BANK_ID or not s.VIETQR_ACCOUNT_NO:
        return ""
    return (
        f"https://img.vietqr.io/image/{quote(s.VIETQR_BANK_ID)}-{quote(s.VIETQR_ACCOUNT_NO)}-compact2.png"
        f"?amount={amount}&addInfo={quote(order_code)}&accountName={quote(s.VIETQR_ACCOUNT_NAME)}"
    )


def serialize_order(order: Order) -> OrderOut:
    return OrderOut(
        id=order.id,
        order_code=order.order_code,
        user_id=order.user_id,
        plan_id=order.plan_id,
        coupon_id=order.coupon_id,
        original_amount=order.original_amount,
        discount_amount=order.discount_amount,
        final_amount=order.final_amount,
        payment_method=order.payment_method,
        status=order.status,
        transaction_ref=order.transaction_ref,
        note=order.note,
        paid_at=order.paid_at,
        created_at=order.created_at,
        username=order.user.username if order.user else None,
        plan_name=order.plan.name if order.plan else None,
        coupon_code=order.coupon.code if order.coupon else None,
        license_key_code=order.license_key.key_code if order.license_key else None,
        qr_url=build_vietqr_url(order.order_code, order.final_amount) if order.status == "pending" else None,
    )


def create_order(
    db: Session,
    *,
    user: User,
    plan_id,
    coupon_code: str | None = None,
    payment_method: str = "vietqr",
    note: str = "",
) -> Order:
    plan = db.get(Plan, plan_id)
    if not plan or not plan.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gói dịch vụ không tồn tại hoặc đã ngừng bán")

    original = plan.price_vnd
    discount = 0
    final_amount = original
    coupon: Coupon | None = None

    if coupon_code and coupon_code.strip():
        coupon, discount, final_amount = validate_and_calculate_coupon(db, coupon_code, original)

    order = Order(
        order_code=generate_order_code(db),
        user_id=user.id,
        plan_id=plan.id,
        coupon_id=coupon.id if coupon else None,
        original_amount=original,
        discount_amount=discount,
        final_amount=final_amount,
        payment_method=payment_method,
        status="pending",
        note=note,
    )
    db.add(order)
    db.flush()

    if final_amount == 0:
        approve_order(db, order=order, actor=user, transaction_ref="FREE-COUPON", commit=False)

    db.commit()
    return db.scalar(
        select(Order)
        .options(selectinload(Order.user), selectinload(Order.plan), selectinload(Order.coupon), selectinload(Order.license_key))
        .execution_options(populate_existing=True)
        .where(Order.id == order.id)
    )


def approve_order(
    db: Session,
    *,
    order: Order,
    actor: User | None = None,
    transaction_ref: str = "",
    note: str = "",
    commit: bool = True,
) -> Order:
    if order.status == "paid":
        return order
    if order.status in ("cancelled", "refunded"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Không thể duyệt đơn đã hủy/hoàn tiền")

    now = datetime.now(timezone.utc)
    order.status = "paid"
    order.paid_at = now
    if transaction_ref:
        order.transaction_ref = transaction_ref[:120]
    if note:
        order.note = note

    if order.coupon_id:
        coupon = db.get(Coupon, order.coupon_id)
        if coupon:
            coupon.used_count += 1

    existing_key = db.scalar(select(LicenseKey).where(LicenseKey.order_id == order.id))
    if not existing_key:
        plan = db.get(Plan, order.plan_id)
        key = create_license_key(
            db,
            plan=plan,
            user_id=order.user_id,
            order_id=order.id,
            note=f"Tự động sinh từ đơn {order.order_code}",
        )
        db.flush()
        key_code = key.key_code
    else:
        key_code = existing_key.key_code

    log_audit(
        db,
        actor=actor,
        action="order.approve",
        target_type="order",
        target_id=str(order.id),
        detail={"order_code": order.order_code, "final_amount": order.final_amount, "key_code": key_code},
    )

    if commit:
        db.commit()
    return db.scalar(
        select(Order)
        .options(selectinload(Order.user), selectinload(Order.plan), selectinload(Order.coupon), selectinload(Order.license_key))
        .execution_options(populate_existing=True)
        .where(Order.id == order.id)
    )
