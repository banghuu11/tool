from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_admin
from app.models.entities import AuditLog, Coupon, LicenseKey, Order, User
from app.schemas.schemas import AdminStatsOut, AuditLogOut

router = APIRouter(prefix="/api/v1/admin", tags=["Admin - Dashboard & Audit"])


@router.get("/stats", response_model=AdminStatsOut)
def get_stats(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    total_users = db.scalar(select(func.count(User.id))) or 0
    active_users = db.scalar(select(func.count(User.id)).where(User.is_active.is_(True))) or 0
    total_keys = db.scalar(select(func.count(LicenseKey.id))) or 0
    active_keys = db.scalar(select(func.count(LicenseKey.id)).where(LicenseKey.status == "active")) or 0
    unused_keys = db.scalar(select(func.count(LicenseKey.id)).where(LicenseKey.status == "unused")) or 0
    total_coupons = db.scalar(select(func.count(Coupon.id))) or 0
    total_orders = db.scalar(select(func.count(Order.id))) or 0
    pending_orders = db.scalar(select(func.count(Order.id)).where(Order.status == "pending")) or 0
    paid_orders = db.scalar(select(func.count(Order.id)).where(Order.status == "paid")) or 0
    total_revenue = db.scalar(select(func.coalesce(func.sum(Order.final_amount), 0)).where(Order.status == "paid")) or 0
    today_revenue = (
        db.scalar(
            select(func.coalesce(func.sum(Order.final_amount), 0)).where(
                Order.status == "paid",
                Order.paid_at >= today_start,
            )
        )
        or 0
    )

    return AdminStatsOut(
        total_users=total_users,
        active_users=active_users,
        total_keys=total_keys,
        active_keys=active_keys,
        unused_keys=unused_keys,
        total_coupons=total_coupons,
        total_orders=total_orders,
        pending_orders=pending_orders,
        paid_orders=paid_orders,
        total_revenue_vnd=int(total_revenue),
        today_revenue_vnd=int(today_revenue),
    )


@router.get("/audit-logs")
def list_audit_logs(
    action: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog)
    if action.strip():
        stmt = stmt.where(AuditLog.action.like(f"%{action.strip()}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [AuditLogOut.model_validate(r) for r in rows], "total": total, "page": page, "page_size": page_size}
