from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# web/backend/app/config.py -> parents: [app, backend, web, <repo root>]
_REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Application settings, populated from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # App
    app_name: str = "OMRChecker Web"
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:5173"

    # Security
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24

    # MongoDB
    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db: str = "omrchecker"

    # Celery / Redis
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # OMRChecker integration
    omrchecker_root: Path = _REPO_ROOT
    storage_dir: Path = _REPO_ROOT / "web" / "storage"
    process_timeout_seconds: int = 1800

    # Uploads
    max_upload_size_mb: int = 50
    allowed_image_extensions: str = "png,jpg,jpeg"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_extensions_set(self) -> set[str]:
        return {
            e.strip().lower().lstrip(".")
            for e in self.allowed_image_extensions.split(",")
            if e.strip()
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
