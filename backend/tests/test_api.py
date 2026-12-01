import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

os.environ["DATABASE_URL"] = "sqlite:///./test_backend.db"

from app.core.database import Base, get_db  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import Plan, User  # noqa: E402

TEST_DB_PATH = Path("./test_backend.db")
engine = create_engine("sqlite:///./test_backend.db", connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        db.add(
            User(
                email="admin@tool.local",
                username="admin",
                password_hash=hash_password("Admin@123456"),
                full_name="Admin",
                role="admin",
                is_active=True,
            )
        )
        db.add(
            Plan(
                code="MONTH_ALL",
                name="Gói 30 Ngày",
                duration_days=30,
                price_vnd=100000,
                max_devices=1,
                allowed_schools=["vhu", "huflit"],
                is_active=True,
            )
        )
        db.commit()
    finally:
        db.close()
    yield


@pytest.fixture(scope="session", autouse=True)
def cleanup_db():
    yield
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()


client = TestClient(app)


def login_token(identifier, password):
    r = client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_full_user_coupon_order_key_hwid_and_admin_crud():
    # 1. Register user
    r = client.post(
        "/api/v1/auth/register",
        json={"email": "sv1@vhu.edu.vn", "username": "sv01", "password": "Password123", "full_name": "Sinh Vien 1"},
    )
    assert r.status_code == 201, r.text
    user_token = r.json()["access_token"]
    user_hdr = {"Authorization": f"Bearer {user_token}"}

    # User cannot access admin endpoint
    r = client.get("/api/v1/admin/stats", headers=user_hdr)
    assert r.status_code == 403

    # 2. Admin login & CRUD Plan + Coupon
    admin_token = login_token("admin", "Admin@123456")
    admin_hdr = {"Authorization": f"Bearer {admin_token}"}

    r = client.get("/api/v1/plans")
    assert r.status_code == 200
    plan_id = r.json()[0]["id"]

    # Create coupon 50% max 40,000đ
    r = client.post(
        "/api/v1/admin/coupons",
        headers=admin_hdr,
        json={"code": "SALE50", "discount_type": "percent", "discount_value": 50, "max_discount_vnd": 40000, "max_uses": 5},
    )
    assert r.status_code == 201, r.text
    coupon_id = r.json()["id"]

    # Preview coupon
    r = client.post("/api/v1/coupons/preview", headers=user_hdr, json={"plan_id": plan_id, "coupon_code": "SALE50"})
    assert r.status_code == 200
    assert r.json()["discount_amount"] == 40000
    assert r.json()["final_amount"] == 60000

    # 3. User creates order
    r = client.post("/api/v1/orders", headers=user_hdr, json={"plan_id": plan_id, "coupon_code": "SALE50"})
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["status"] == "pending"
    assert order["final_amount"] == 60000

    # 4. Admin approves order -> auto generates key
    r = client.post(f"/api/v1/admin/orders/{order['id']}/approve", headers=admin_hdr, json={"transaction_ref": "VCB123"})
    assert r.status_code == 200, r.text
    approved = r.json()
    assert approved["status"] == "paid"
    key_code = approved["license_key_code"]
    assert key_code

    # 5. User activates key on device 1
    r = client.post(
        "/api/v1/license/activate",
        headers=user_hdr,
        json={"key_code": key_code, "hwid": "device-mac-01", "device_name": "MacBook Pro"},
    )
    assert r.status_code == 200, r.text
    key_id = r.json()["id"]
    assert r.json()["status"] == "active"

    # Verify on device 1 -> valid
    r = client.post(
        "/api/v1/license/verify",
        headers=user_hdr,
        json={"hwid": "device-mac-01", "school": "huflit"},
    )
    assert r.status_code == 200
    assert r.json()["valid"] is True

    # Verify on device 2 -> blocked (max_devices=1)
    r = client.post(
        "/api/v1/license/verify",
        headers=user_hdr,
        json={"hwid": "device-win-02", "school": "huflit"},
    )
    assert r.status_code == 200
    assert r.json()["valid"] is False

    # 6. Admin resets HWID & extends key
    r = client.post(f"/api/v1/admin/keys/{key_id}/reset-hwid", headers=admin_hdr)
    assert r.status_code == 200
    assert r.json()["devices"] == []

    r = client.post(f"/api/v1/admin/keys/{key_id}/extend", headers=admin_hdr, json={"add_days": 15})
    assert r.status_code == 200

    # Now device 2 can verify
    r = client.post(
        "/api/v1/license/verify",
        headers=user_hdr,
        json={"hwid": "device-win-02", "school": "vhu"},
    )
    assert r.status_code == 200
    assert r.json()["valid"] is True

    r = client.get("/api/v1/license/my-keys", headers=user_hdr)
    assert r.status_code == 200
    my_devices = r.json()[0]["devices"]
    assert len(my_devices) == 1

    # User self-removes their own device
    r = client.delete(f"/api/v1/license/my-keys/{key_id}/devices/{my_devices[0]['id']}", headers=user_hdr)
    assert r.status_code == 200
    assert r.json()["devices"] == []

    # 7. Admin batch keys + user CRUD + stats + audit logs
    r = client.post("/api/v1/admin/keys/batch", headers=admin_hdr, json={"quantity": 3, "duration_days": 7, "prefix": "PROMO"})
    assert r.status_code == 201
    assert len(r.json()) == 3

    r = client.patch(f"/api/v1/admin/coupons/{coupon_id}", headers=admin_hdr, json={"is_active": False})
    assert r.status_code == 200
    assert r.json()["is_active"] is False

    r = client.get("/api/v1/admin/stats", headers=admin_hdr)
    assert r.status_code == 200
    assert r.json()["total_revenue_vnd"] == 60000
    assert r.json()["paid_orders"] == 1

    r = client.get("/api/v1/admin/audit-logs", headers=admin_hdr)
    assert r.status_code == 200
    assert r.json()["total"] >= 4
