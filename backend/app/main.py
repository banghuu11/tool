from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers import (
    admin_coupons,
    admin_dashboard,
    admin_keys,
    admin_orders,
    admin_plans,
    admin_users,
    auth,
    license,
    store,
)

settings = get_settings()

app = FastAPI(
    title="Course Auto-Register Central Backend",
    version="1.0.0",
    description="API quản lý User, License Key, Gói dịch vụ, Mã giảm giá, Thanh toán và Admin CRUD.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["Health"])
def health():
    return {"ok": True, "service": "vhu-register-backend"}


app.include_router(auth.router)
app.include_router(license.router)
app.include_router(store.router)
app.include_router(admin_users.router)
app.include_router(admin_plans.router)
app.include_router(admin_keys.router)
app.include_router(admin_coupons.router)
app.include_router(admin_orders.router)
app.include_router(admin_dashboard.router)
