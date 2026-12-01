"""Bootstrap default Admin account and sample plans on startup."""
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.entities import Plan, User


DEFAULT_PLANS = [
    {
        "code": "WEEK_ALL",
        "name": "Gói 7 Ngày (VHU + HUFLIT)",
        "description": "Dùng đầy đủ tính năng canh môn cho cả VHU và HUFLIT trong 7 ngày.",
        "duration_days": 7,
        "price_vnd": 29000,
        "max_devices": 1,
        "allowed_schools": ["vhu", "huflit"],
    },
    {
        "code": "MONTH_ALL",
        "name": "Gói 30 Ngày (VHU + HUFLIT)",
        "description": "Canh slot không giới hạn suốt 30 ngày cho cả 2 cổng trường.",
        "duration_days": 30,
        "price_vnd": 69000,
        "max_devices": 1,
        "allowed_schools": ["vhu", "huflit"],
    },
    {
        "code": "SEMESTER_PRO",
        "name": "Gói Học Kỳ 120 Ngày (2 Máy)",
        "description": "Dùng xuyên suốt học kỳ, hỗ trợ tối đa 2 thiết bị.",
        "duration_days": 120,
        "price_vnd": 149000,
        "max_devices": 2,
        "allowed_schools": ["vhu", "huflit"],
    },
]


def seed() -> None:
    settings = get_settings()
    db = SessionLocal()
    try:
        admin = db.scalar(select(User).where(User.email == settings.ADMIN_BOOTSTRAP_EMAIL))
        if not admin:
            admin = User(
                email=settings.ADMIN_BOOTSTRAP_EMAIL,
                username=settings.ADMIN_BOOTSTRAP_USERNAME,
                password_hash=hash_password(settings.ADMIN_BOOTSTRAP_PASSWORD),
                full_name="System Admin",
                role="admin",
                is_active=True,
            )
            db.add(admin)

        for p in DEFAULT_PLANS:
            exists = db.scalar(select(Plan).where(Plan.code == p["code"]))
            if not exists:
                db.add(Plan(**p))

        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    seed()
