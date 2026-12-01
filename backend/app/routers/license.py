import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.entities import KeyDevice, LicenseKey, User
from app.schemas.schemas import (
    LicenseActivateRequest,
    LicenseKeyOut,
    LicenseVerifyRequest,
    LicenseVerifyResponse,
)
from app.services.audit_service import log_audit
from app.services.license_service import (
    activate_key_for_user,
    serialize_license_key,
    verify_user_license,
)

router = APIRouter(prefix="/api/v1/license", tags=["License"])


@router.post("/activate", response_model=LicenseKeyOut)
def activate(
    payload: LicenseActivateRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.client.host if request.client else ""
    key = activate_key_for_user(
        db,
        user=user,
        key_code=payload.key_code,
        hwid=payload.hwid,
        device_name=payload.device_name,
        client_ip=ip,
    )
    log_audit(
        db,
        actor=user,
        action="license.activate",
        target_type="license_key",
        target_id=str(key.id),
        detail={"key_code": key.key_code, "device_name": payload.device_name},
    )
    db.commit()
    return serialize_license_key(key)


@router.post("/verify", response_model=LicenseVerifyResponse)
def verify(
    payload: LicenseVerifyRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.client.host if request.client else ""
    return verify_user_license(
        db,
        user=user,
        hwid=payload.hwid,
        key_code=payload.key_code,
        device_name=payload.device_name,
        school=payload.school,
        client_ip=ip,
    )


@router.get("/my-keys", response_model=list[LicenseKeyOut])
def my_keys(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(LicenseKey)
        .options(selectinload(LicenseKey.devices), selectinload(LicenseKey.user), selectinload(LicenseKey.plan))
        .where(LicenseKey.user_id == user.id)
        .order_by(LicenseKey.created_at.desc())
    ).all()
    return [serialize_license_key(k) for k in rows]


@router.delete("/my-keys/{key_id}/devices/{device_id}", response_model=LicenseKeyOut)
def remove_my_key_device(
    key_id: uuid.UUID,
    device_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    key = db.scalar(
        select(LicenseKey)
        .options(selectinload(LicenseKey.devices), selectinload(LicenseKey.user), selectinload(LicenseKey.plan))
        .where(LicenseKey.id == key_id, LicenseKey.user_id == user.id)
    )
    if not key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy Key thuộc tài khoản của bạn")
    dev = db.scalar(select(KeyDevice).where(KeyDevice.id == device_id, KeyDevice.license_key_id == key.id))
    if not dev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy thiết bị")
    dev_name = dev.device_name
    db.delete(dev)
    log_audit(
        db,
        actor=user,
        action="license.device_unbind",
        target_type="license_key",
        target_id=str(key.id),
        detail={"key_code": key.key_code, "device_name": dev_name},
    )
    db.commit()
    reloaded = db.scalar(
        select(LicenseKey)
        .options(selectinload(LicenseKey.devices), selectinload(LicenseKey.user), selectinload(LicenseKey.plan))
        .execution_options(populate_existing=True)
        .where(LicenseKey.id == key.id)
    )
    return serialize_license_key(reloaded)
