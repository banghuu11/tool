from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# --- Auth ---
class RegisterRequest(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(default="", max_length=120)


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=2, max_length=255)  # email or username
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    username: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Admin User CRUD ---
class AdminUserCreate(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(default="", max_length=120)
    role: Literal["user", "admin"] = "user"
    is_active: bool = True


class AdminUserUpdate(BaseModel):
    email: EmailStr | None = None
    username: str | None = Field(default=None, min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str | None = Field(default=None, min_length=6, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)
    role: Literal["user", "admin"] | None = None
    is_active: bool | None = None


# --- Plans ---
class PlanCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=120)
    description: str = ""
    duration_days: int = Field(ge=1, le=3650)
    price_vnd: int = Field(ge=0)
    max_devices: int = Field(default=1, ge=1, le=20)
    allowed_schools: list[str] = Field(default_factory=lambda: ["vhu", "huflit"])
    is_active: bool = True


class PlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None
    duration_days: int | None = Field(default=None, ge=1, le=3650)
    price_vnd: int | None = Field(default=None, ge=0)
    max_devices: int | None = Field(default=None, ge=1, le=20)
    allowed_schools: list[str] | None = None
    is_active: bool | None = None


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    description: str
    duration_days: int
    price_vnd: int
    max_devices: int
    allowed_schools: list[str]
    is_active: bool
    created_at: datetime


# --- Coupons ---
class CouponCreate(BaseModel):
    code: str = Field(min_length=2, max_length=50)
    discount_type: Literal["percent", "fixed"]
    discount_value: int = Field(ge=1)
    min_order_vnd: int = Field(default=0, ge=0)
    max_discount_vnd: int | None = Field(default=None, ge=0)
    max_uses: int | None = Field(default=None, ge=1)
    starts_at: datetime | None = None
    expires_at: datetime | None = None
    is_active: bool = True


class CouponUpdate(BaseModel):
    discount_type: Literal["percent", "fixed"] | None = None
    discount_value: int | None = Field(default=None, ge=1)
    min_order_vnd: int | None = Field(default=None, ge=0)
    max_discount_vnd: int | None = Field(default=None, ge=0)
    max_uses: int | None = Field(default=None, ge=1)
    starts_at: datetime | None = None
    expires_at: datetime | None = None
    is_active: bool | None = None


class CouponOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    discount_type: str
    discount_value: int
    min_order_vnd: int
    max_discount_vnd: int | None
    max_uses: int | None
    used_count: int
    starts_at: datetime | None
    expires_at: datetime | None
    is_active: bool
    created_at: datetime


class CouponPreviewRequest(BaseModel):
    plan_id: uuid.UUID
    coupon_code: str = Field(min_length=1, max_length=50)


class CouponPreviewOut(BaseModel):
    valid: bool
    coupon_code: str
    original_amount: int
    discount_amount: int
    final_amount: int
    message: str = ""


# --- License Keys ---
class KeyDeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hwid_hash: str
    device_name: str
    last_ip: str
    last_seen_at: datetime


class LicenseKeyCreate(BaseModel):
    plan_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    duration_days: int = Field(default=30, ge=1, le=3650)
    max_devices: int = Field(default=1, ge=1, le=20)
    allowed_schools: list[str] = Field(default_factory=lambda: ["vhu", "huflit"])
    note: str = ""
    prefix: str = Field(default="KEY", min_length=2, max_length=10)


class LicenseKeyBatchCreate(LicenseKeyCreate):
    quantity: int = Field(default=5, ge=1, le=200)


class LicenseKeyUpdate(BaseModel):
    user_id: uuid.UUID | None = None
    status: Literal["unused", "active", "expired", "revoked"] | None = None
    duration_days: int | None = Field(default=None, ge=1, le=3650)
    max_devices: int | None = Field(default=None, ge=1, le=20)
    allowed_schools: list[str] | None = None
    expires_at: datetime | None = None
    note: str | None = None


class LicenseKeyExtendRequest(BaseModel):
    add_days: int = Field(ge=1, le=3650)


class LicenseKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key_code: str
    plan_id: uuid.UUID | None
    user_id: uuid.UUID | None
    order_id: uuid.UUID | None
    status: str
    duration_days: int
    max_devices: int
    allowed_schools: list[str]
    activated_at: datetime | None
    expires_at: datetime | None
    note: str
    created_at: datetime
    devices: list[KeyDeviceOut] = []
    username: str | None = None
    plan_name: str | None = None


class LicenseActivateRequest(BaseModel):
    key_code: str = Field(min_length=4, max_length=64)
    hwid: str = Field(min_length=4, max_length=128)
    device_name: str = Field(default="", max_length=120)


class LicenseVerifyRequest(BaseModel):
    key_code: str | None = None
    hwid: str = Field(min_length=4, max_length=128)
    device_name: str = Field(default="", max_length=120)
    school: str | None = None


class LicenseVerifyResponse(BaseModel):
    valid: bool
    reason: str = ""
    key_code: str | None = None
    status: str | None = None
    expires_at: datetime | None = None
    allowed_schools: list[str] = []
    max_devices: int = 0
    used_devices: int = 0


# --- Orders / Payments ---
class OrderCreateRequest(BaseModel):
    plan_id: uuid.UUID
    coupon_code: str | None = None
    payment_method: Literal["vietqr", "manual"] = "vietqr"
    note: str = ""


class AdminOrderCreate(BaseModel):
    user_id: uuid.UUID
    plan_id: uuid.UUID
    coupon_code: str | None = None
    payment_method: Literal["vietqr", "manual"] = "manual"
    status: Literal["pending", "paid"] = "pending"
    transaction_ref: str = ""
    note: str = ""


class AdminOrderUpdate(BaseModel):
    status: Literal["pending", "paid", "cancelled", "refunded"] | None = None
    transaction_ref: str | None = None
    note: str | None = None


class OrderApproveRequest(BaseModel):
    transaction_ref: str = ""
    note: str = ""


class PaymentWebhookRequest(BaseModel):
    order_code: str
    amount: int
    transaction_ref: str = ""


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_code: str
    user_id: uuid.UUID
    plan_id: uuid.UUID
    coupon_id: uuid.UUID | None
    original_amount: int
    discount_amount: int
    final_amount: int
    payment_method: str
    status: str
    transaction_ref: str
    note: str
    paid_at: datetime | None
    created_at: datetime
    username: str | None = None
    plan_name: str | None = None
    coupon_code: str | None = None
    license_key_code: str | None = None
    qr_url: str | None = None


# --- Audit & Dashboard ---
class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_id: uuid.UUID | None
    actor_username: str
    action: str
    target_type: str
    target_id: str
    detail: dict
    created_at: datetime


class AdminStatsOut(BaseModel):
    total_users: int
    active_users: int
    total_keys: int
    active_keys: int
    unused_keys: int
    total_coupons: int
    total_orders: int
    pending_orders: int
    paid_orders: int
    total_revenue_vnd: int
    today_revenue_vnd: int
