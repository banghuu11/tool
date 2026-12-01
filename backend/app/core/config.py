from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/vhu_register"
    JWT_SECRET: str = "change-me-in-production-super-secret-key-32-chars"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440
    REFRESH_EXPIRE_DAYS: int = 30

    ADMIN_BOOTSTRAP_EMAIL: str = "admin@tool.local"
    ADMIN_BOOTSTRAP_USERNAME: str = "admin"
    ADMIN_BOOTSTRAP_PASSWORD: str = "Admin@123456"

    PAYMENT_WEBHOOK_SECRET: str = "dev-webhook-secret"
    VIETQR_BANK_ID: str = "MB"
    VIETQR_ACCOUNT_NO: str = "0123456789"
    VIETQR_ACCOUNT_NAME: str = "NGUYEN VAN A"

    CORS_ORIGINS: str = "http://127.0.0.1:8765,http://localhost:8765,http://127.0.0.1:5173,http://localhost:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
