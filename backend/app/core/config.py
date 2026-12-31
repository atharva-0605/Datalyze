import os
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_DEFAULT_ENV_FILE = os.path.join(_BACKEND_DIR, ".env")

_WEAK_SECRET_KEYS = {
    "",
    "datalyze_ai_super_secret_jwt_sign_key_do_not_use_in_production",
    "PRODUCTION_REPLACE_WITH_A_SECURE_RANDOM_HASH_STRING",
    "DATALYZE_AI_REPLACE_WITH_A_SECURE_RANDOM_HASH_STRING_FOR_JWT",
    "secret",
    "changeme",
}


class Settings(BaseSettings):
    PROJECT_NAME: str = "Datalyze AI"
    API_V1_STR: str = "/api/v1"
    ENV: str = "development"  # development | staging | production | test

    # Security — MUST be provided via environment or backend/.env (no weak fallback)
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # CORS / WebSocket Allowed Origins
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./datalyze.db"

    # Storage & Ingestion Limits
    STORAGE_BACKEND: str = "local"  # local | supabase
    STORAGE_DIR: str = "./storage"
    MAX_UPLOAD_SIZE_MB: int = 50
    MAX_WORKSPACE_STORAGE_MB: int = 50
    MAX_GLOBAL_STORAGE_MB: int = 800

    # Optional compiled React frontend dist directory (auto-detected if present)
    FRONTEND_DIST_DIR: str = ""

    # Supabase Private Object Storage (required when STORAGE_BACKEND=supabase or ENV=production)
    SUPABASE_URL: str = ""
    SUPABASE_SECRET_KEY: str = ""
    SUPABASE_STORAGE_BUCKET: str = ""

    # Analytics & Memory Safeguards (tuned for single-worker 512 MB deployments)
    MAX_ANALYTICS_ROWS: int = 100_000
    SILHOUETTE_MAX_SAMPLES: int = 1000
    MAX_CONCURRENT_HEAVY_TASKS: int = 2

    # Groq Cloud
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-20b"

    # Email Delivery Configuration (provider: auto | smtp | brevo | disabled)
    # In production on Render Free, use EMAIL_PROVIDER=brevo with EMAIL_ENABLED=true
    EMAIL_ENABLED: bool | None = None
    EMAIL_PROVIDER: str = "smtp"  # smtp | brevo | disabled
    EMAIL_FROM_ADDRESS: str = ""
    EMAIL_FROM_NAME: str = "Datalyze AI"
    EMAIL_ALLOWED_RECIPIENTS: str = ""  # Optional comma-separated extra approved recipients
    EMAIL_LIMIT_USER_PER_DAY: int = 5
    EMAIL_LIMIT_WORKSPACE_PER_DAY: int = 10
    EMAIL_LIMIT_GLOBAL_PER_DAY: int = 50
    BREVO_API_KEY: str = ""

    # Legacy SMTP Configuration (preserved for local development; set SMTP_ENABLED=false on Render Free)
    SMTP_ENABLED: bool = True
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 1025
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""

    @property
    def is_production(self) -> bool:
        return (self.ENV or "").strip().lower() == "production"

    @field_validator("ENV")
    @classmethod
    def validate_env(cls, value: str) -> str:
        cleaned = (value or "development").strip().lower()
        if cleaned not in {"development", "staging", "production", "test"}:
            raise ValueError("ENV must be one of: development, staging, production, test.")
        return cleaned

    @field_validator("SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if cleaned in _WEAK_SECRET_KEYS or len(cleaned) < 32:
            raise ValueError(
                "SECRET_KEY must be configured with a strong random value of at least 32 characters."
            )
        return cleaned

    model_config = SettingsConfigDict(
        env_file=_DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()

# Ensure local storage directory exists
os.makedirs(settings.STORAGE_DIR, exist_ok=True)
