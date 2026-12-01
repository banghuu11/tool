import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_admin
from app.models.entities import Plan, User
from app.schemas.schemas import PlanCreate, PlanOut, PlanUpdate
from app.services.audit_service import log_audit

router = APIRouter(prefix="/api/v1/admin/plans", tags=["Admin - Plans"])


@router.get("", response_model=list[PlanOut])
def list_plans(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(Plan).order_by(Plan.price_vnd.asc())).all()
    return [PlanOut.model_validate(p) for p in rows]


@router.post("", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
def create_plan(
    payload: PlanCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    code = payload.code.strip().upper()
    if db.scalar(select(Plan.id).where(Plan.code == code)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Mã gói đã tồn tại")

    plan = Plan(
        code=code,
        name=payload.name.strip(),
        description=payload.description.strip(),
        duration_days=payload.duration_days,
        price_vnd=payload.price_vnd,
        max_devices=payload.max_devices,
        allowed_schools=[s.strip().lower() for s in payload.allowed_schools if s.strip()],
        is_active=payload.is_active,
    )
    db.add(plan)
    db.flush()
    log_audit(db, actor=admin, action="admin.plan.create", target_type="plan", target_id=str(plan.id), detail={"code": code})
    db.commit()
    db.refresh(plan)
    return PlanOut.model_validate(plan)


@router.patch("/{plan_id}", response_model=PlanOut)
def update_plan(
    plan_id: uuid.UUID,
    payload: PlanUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    plan = db.get(Plan, plan_id)
    if not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy gói")

    for field in ("name", "description", "duration_days", "price_vnd", "max_devices", "is_active"):
        val = getattr(payload, field)
        if val is not None:
            setattr(plan, field, val.strip() if isinstance(val, str) else val)
    if payload.allowed_schools is not None:
        plan.allowed_schools = [s.strip().lower() for s in payload.allowed_schools if s.strip()]

    log_audit(db, actor=admin, action="admin.plan.update", target_type="plan", target_id=str(plan.id), detail={"code": plan.code})
    db.commit()
    db.refresh(plan)
    return PlanOut.model_validate(plan)


@router.delete("/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_plan(
    plan_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    plan = db.get(Plan, plan_id)
    if not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy gói")
    code = plan.code
    try:
        db.delete(plan)
        log_audit(db, actor=admin, action="admin.plan.delete", target_type="plan", target_id=str(plan_id), detail={"code": code})
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Gói đã phát sinh đơn hàng, hãy ẩn (tắt is_active) thay vì xóa")
