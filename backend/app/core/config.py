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

    # Security — MUST be provided via environment or backend/.env (no weak fallback)
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # CORS / WebSocket Allowed Origins
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./datalyze.db"

    # Storage & Ingestion Limits
    STORAGE_DIR: str = "./storage"
    MAX_UPLOAD_SIZE_MB: int = 50

    # Groq Cloud
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-20b"

    # SMTP Configuration
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 1025
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""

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
