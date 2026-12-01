from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Coupon


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def validate_and_calculate_coupon(db: Session, code: str, order_amount: int) -> tuple[Coupon, int, int]:
    clean = (code or "").strip().upper()
    if not clean:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mã giảm giá không hợp lệ")

    coupon = db.scalar(select(Coupon).where(Coupon.code == clean))
    if not coupon:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy mã giảm giá")
    if not coupon.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mã giảm giá đã bị tắt")

    now = datetime.now(timezone.utc)
    starts = _as_utc(coupon.starts_at)
    expires = _as_utc(coupon.expires_at)
    if starts and now < starts:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mã giảm giá chưa đến thời gian áp dụng")
    if expires and now > expires:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mã giảm giá đã hết hạn")
    if coupon.max_uses is not None and coupon.used_count >= coupon.max_uses:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mã giảm giá đã hết lượt sử dụng")
    if order_amount < coupon.min_order_vnd:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Đơn hàng tối thiểu {coupon.min_order_vnd:,}đ mới dùng được mã này",
        )

    if coupon.discount_type == "percent":
        discount = (order_amount * coupon.discount_value) // 100
        if coupon.max_discount_vnd is not None:
            discount = min(discount, coupon.max_discount_vnd)
    else:
        discount = coupon.discount_value

    discount = max(0, min(discount, order_amount))
    final_amount = max(0, order_amount - discount)
    return coupon, discount, final_amount
