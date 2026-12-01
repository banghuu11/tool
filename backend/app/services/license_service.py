from datetime import datetime, timedelta, timezone
import hashlib
import secrets

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.entities import KeyDevice, LicenseKey, Plan, User
from app.schemas.schemas import KeyDeviceOut, LicenseKeyOut, LicenseVerifyResponse

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_hwid(raw_hwid: str) -> str:
    clean = (raw_hwid or "").strip()
    if len(clean) == 64 and all(c in "0123456789abcdef" for c in clean.lower()):
        return clean.lower()
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()


def generate_key_code(db: Session, prefix: str = "KEY") -> str:
    clean_prefix = "".join(c for c in (prefix or "KEY").upper() if c.isalnum())[:10] or "KEY"
    for _ in range(20):
        parts = ["".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(3)]
        code = f"{clean_prefix}-{'-'.join(parts)}"
        if not db.scalar(select(LicenseKey.id).where(LicenseKey.key_code == code)):
            return code
    raise HTTPException(status_code=500, detail="Không thể sinh mã key duy nhất")


def create_license_key(
    db: Session,
    *,
    plan: Plan | None = None,
    user_id=None,
    order_id=None,
    duration_days: int | None = None,
    max_devices: int | None = None,
    allowed_schools: list[str] | None = None,
    note: str = "",
    prefix: str = "KEY",
) -> LicenseKey:
    key = LicenseKey(
        key_code=generate_key_code(db, prefix=prefix),
        plan_id=plan.id if plan else None,
        user_id=user_id,
        order_id=order_id,
        status="unused",
        duration_days=duration_days if duration_days is not None else (plan.duration_days if plan else 30),
        max_devices=max_devices if max_devices is not None else (plan.max_devices if plan else 1),
        allowed_schools=allowed_schools if allowed_schools is not None else (list(plan.allowed_schools) if plan else ["vhu", "huflit"]),
        note=note,
    )
    db.add(key)
    return key


def serialize_license_key(key: LicenseKey) -> LicenseKeyOut:
    return LicenseKeyOut(
        id=key.id,
        key_code=key.key_code,
        plan_id=key.plan_id,
        user_id=key.user_id,
        order_id=key.order_id,
        status=key.status,
        duration_days=key.duration_days,
        max_devices=key.max_devices,
        allowed_schools=key.allowed_schools or [],
        activated_at=key.activated_at,
        expires_at=key.expires_at,
        note=key.note,
        created_at=key.created_at,
        devices=[KeyDeviceOut.model_validate(d) for d in (key.devices or [])],
        username=key.user.username if key.user else None,
        plan_name=key.plan.name if key.plan else None,
    )


def activate_key_for_user(
    db: Session,
    *,
    user: User,
    key_code: str,
    hwid: str,
    device_name: str = "",
    client_ip: str = "",
) -> LicenseKey:
    clean_code = (key_code or "").strip().upper()
    key = db.scalar(
        select(LicenseKey)
        .options(selectinload(LicenseKey.devices), selectinload(LicenseKey.user), selectinload(LicenseKey.plan))
        .where(LicenseKey.key_code == clean_code)
    )
    if not key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mã Key không tồn tại")
    if key.status == "revoked":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Key này đã bị thu hồi")

    now = datetime.now(timezone.utc)
    if key.expires_at and _as_utc(key.expires_at) <= now:
        key.status = "expired"
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Key này đã hết hạn sử dụng")

    if key.user_id is not None and key.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Key này đã thuộc về tài khoản khác")

    if key.status == "unused":
        key.user_id = user.id
        key.status = "active"
        key.activated_at = now
        if key.expires_at is None:
            key.expires_at = now + timedelta(days=key.duration_days)
    elif key.status != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Key đang ở trạng thái {key.status}")

    hwid_hash = hash_hwid(hwid)
    existing_dev = next((d for d in key.devices if d.hwid_hash == hwid_hash), None)
    if existing_dev:
        existing_dev.last_seen_at = now
        existing_dev.last_ip = client_ip
        if device_name:
            existing_dev.device_name = device_name[:120]
    else:
        if len(key.devices) >= key.max_devices:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Key đã đạt giới hạn thiết bị ({key.max_devices} máy). Liên hệ Admin để Reset HWID.",
            )
        db.add(
            KeyDevice(
                license_key_id=key.id,
                hwid_hash=hwid_hash,
                device_name=device_name[:120],
                last_ip=client_ip,
                last_seen_at=now,
            )
        )

    db.commit()
    db.refresh(key)
    return key


def verify_user_license(
    db: Session,
    *,
    user: User,
    hwid: str,
    key_code: str | None = None,
    device_name: str = "",
    school: str | None = None,
    client_ip: str = "",
) -> LicenseVerifyResponse:
    now = datetime.now(timezone.utc)
    hwid_hash = hash_hwid(hwid)

    stmt = (
        select(LicenseKey)
        .options(selectinload(LicenseKey.devices))
        .where(LicenseKey.user_id == user.id)
        .order_by(LicenseKey.expires_at.desc().nullslast())
    )
    if key_code:
        stmt = stmt.where(LicenseKey.key_code == key_code.strip().upper())
    else:
        stmt = stmt.where(LicenseKey.status == "active")

    keys = list(db.scalars(stmt).all())
    if not keys:
        return LicenseVerifyResponse(valid=False, reason="Tài khoản chưa có Key đang hoạt động")

    last_reason = "Key không hợp lệ"
    for key in keys:
        if key.status == "revoked":
            last_reason = "Key đã bị thu hồi"
            continue
        if key.status != "active":
            last_reason = f"Key chưa được kích hoạt ({key.status})"
            continue
        exp = _as_utc(key.expires_at)
        if exp and exp <= now:
            key.status = "expired"
            db.commit()
            last_reason = "Key đã hết hạn sử dụng"
            continue

        schools = [s.lower() for s in (key.allowed_schools or [])]
        if school and schools and school.lower() not in schools:
            last_reason = f"Key này không hỗ trợ cổng trường {school.upper()}"
            continue

        existing_dev = next((d for d in key.devices if d.hwid_hash == hwid_hash), None)
        if existing_dev:
            existing_dev.last_seen_at = now
            existing_dev.last_ip = client_ip
            if device_name:
                existing_dev.device_name = device_name[:120]
            db.commit()
            return LicenseVerifyResponse(
                valid=True,
                key_code=key.key_code,
                status=key.status,
                expires_at=key.expires_at,
                allowed_schools=schools,
                max_devices=key.max_devices,
                used_devices=len(key.devices),
            )
        if len(key.devices) < key.max_devices:
            db.add(
                KeyDevice(
                    license_key_id=key.id,
                    hwid_hash=hwid_hash,
                    device_name=device_name[:120],
                    last_ip=client_ip,
                    last_seen_at=now,
                )
            )
            db.commit()
            return LicenseVerifyResponse(
                valid=True,
                key_code=key.key_code,
                status=key.status,
                expires_at=key.expires_at,
                allowed_schools=schools,
                max_devices=key.max_devices,
                used_devices=len(key.devices) + 1,
            )
        last_reason = f"Key đã vượt quá giới hạn thiết bị ({key.max_devices} máy)"

    return LicenseVerifyResponse(valid=False, reason=last_reason)
