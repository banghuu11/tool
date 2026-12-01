from datetime import datetime, timedelta, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.security import require_admin
from app.models.entities import KeyDevice, LicenseKey, Plan, User
from app.schemas.schemas import (
    LicenseKeyBatchCreate,
    LicenseKeyCreate,
    LicenseKeyExtendRequest,
    LicenseKeyOut,
    LicenseKeyUpdate,
)
from app.services.audit_service import log_audit
from app.services.license_service import create_license_key, serialize_license_key

router = APIRouter(prefix="/api/v1/admin/keys", tags=["Admin - License Keys"])


@router.get("")
def list_keys(
    q: str = "",
    key_status: str | None = Query(default=None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(LicenseKey)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(func.lower(LicenseKey.key_code).like(like))
    if key_status:
        stmt = stmt.where(LicenseKey.status == key_status)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.options(selectinload(LicenseKey.devices), selectinload(LicenseKey.user), selectinload(LicenseKey.plan))
        .order_by(LicenseKey.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {"items": [serialize_license_key(k) for k in rows], "total": total, "page": page, "page_size": page_size}


@router.post("", response_model=LicenseKeyOut, status_code=status.HTTP_201_CREATED)
def create_key(
    payload: LicenseKeyCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    plan = db.get(Plan, payload.plan_id) if payload.plan_id else None
    if payload.plan_id and not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy gói")

    key = create_license_key(
        db,
        plan=plan,
        user_id=payload.user_id,
        duration_days=payload.duration_days if not plan else None,
        max_devices=payload.max_devices if not plan else None,
        allowed_schools=payload.allowed_schools if not plan else None,
        note=payload.note,
        prefix=payload.prefix,
    )
    db.flush()
    log_audit(db, actor=admin, action="admin.key.create", target_type="license_key", target_id=str(key.id), detail={"key_code": key.key_code})
    db.commit()
    loaded = db.scalar(
        select(LicenseKey)
        .options(selectinload(LicenseKey.devices), selectinload(LicenseKey.user), selectinload(LicenseKey.plan))
        .where(LicenseKey.id == key.id)
    )
    return serialize_license_key(loaded)


@router.post("/batch", response_model=list[LicenseKeyOut], status_code=status.HTTP_201_CREATED)
def create_keys_batch(
    payload: LicenseKeyBatchCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    plan = db.get(Plan, payload.plan_id) if payload.plan_id else None
    if payload.plan_id and not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy gói")

    created_ids = []
    for _ in range(payload.quantity):
        key = create_license_key(
            db,
            plan=plan,
            user_id=payload.user_id,
            duration_days=payload.duration_days if not plan else None,
            max_devices=payload.max_devices if not plan else None,
            allowed_schools=payload.allowed_schools if not plan else None,
            note=payload.note,
            prefix=payload.prefix,
        )
        db.flush()
        created_ids.append(key.id)

    log_audit(
        db,
        actor=admin,
        action="admin.key.batch_create",
        target_type="license_key",
        target_id="",
        detail={"quantity": payload.quantity, "prefix": payload.prefix},
    )
    db.commit()

    rows = db.scalars(
        select(LicenseKey)
        .options(selectinload(LicenseKey.devices), selectinload(LicenseKey.user), selectinload(LicenseKey.plan))
        .where(LicenseKey.id.in_(created_ids))
        .order_by(LicenseKey.created_at.desc())
    ).all()
    return [serialize_license_key(k) for k in rows]


@router.patch("/{key_id}", response_model=LicenseKeyOut)
def update_key(
    key_id: uuid.UUID,
    payload: LicenseKeyUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    key = db.get(LicenseKey, key_id)
    if not key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy key")

    for field in ("user_id", "status", "duration_days", "max_devices", "expires_at", "note"):
        val = getattr(payload, field)
        if val is not None:
            setattr(key, field, val)
    if payload.allowed_schools is not None:
        key.allowed_schools = [s.strip().lower() for s in payload.allowed_schools if s.strip()]

    log_audit(
        db,
        actor=admin,
        action="admin.key.update",
        target_type="license_key",
        target_id=str(key.id),
        detail={"key_code": key.key_code, "status": key.status},
    )
    db.commit()
    loaded = db.scalar(
        select(LicenseKey)
        .options(selectinload(LicenseKey.devices), selectinload(LicenseKey.user), selectinload(LicenseKey.plan))
        .where(LicenseKey.id == key_id)
    )
    return serialize_license_key(loaded)


@router.post("/{key_id}/extend", response_model=LicenseKeyOut)
def extend_key(
    key_id: uuid.UUID,
    payload: LicenseKeyExtendRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    key = db.get(LicenseKey, key_id)
    if not key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy key")

    now = datetime.now(timezone.utc)
    if key.status == "unused":
        key.duration_days += payload.add_days
    else:
        base = key.expires_at
        if base and base.tzinfo is None:
            base = base.replace(tzinfo=timezone.utc)
        start = base if (base and base > now) else now
        key.expires_at = start + timedelta(days=payload.add_days)
        if key.status == "expired":
            key.status = "active"

    log_audit(
        db,
        actor=admin,
        action="admin.key.extend",
        target_type="license_key",
        target_id=str(key.id),
        detail={"key_code": key.key_code, "add_days": payload.add_days},
    )
    db.commit()
    loaded = db.scalar(
        select(LicenseKey)
        .options(selectinload(LicenseKey.devices), selectinload(LicenseKey.user), selectinload(LicenseKey.plan))
        .where(LicenseKey.id == key_id)
    )
    return serialize_license_key(loaded)


@router.post("/{key_id}/reset-hwid", response_model=LicenseKeyOut)
def reset_hwid(
    key_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    key = db.get(LicenseKey, key_id)
    if not key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy key")

    devices = db.scalars(select(KeyDevice).where(KeyDevice.license_key_id == key_id)).all()
    for d in devices:
        db.delete(d)

    log_audit(
        db,
        actor=admin,
        action="admin.key.reset_hwid",
        target_type="license_key",
        target_id=str(key.id),
        detail={"key_code": key.key_code, "removed_devices": len(devices)},
    )
    db.commit()
    loaded = db.scalar(
        select(LicenseKey)
        .options(selectinload(LicenseKey.devices), selectinload(LicenseKey.user), selectinload(LicenseKey.plan))
        .where(LicenseKey.id == key_id)
    )
    return serialize_license_key(loaded)


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_key(
    key_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    key = db.get(LicenseKey, key_id)
    if not key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy key")
    code = key.key_code
    db.delete(key)
    log_audit(db, actor=admin, action="admin.key.delete", target_type="license_key", target_id=str(key_id), detail={"key_code": code})
    db.commit()
