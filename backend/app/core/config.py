"""Application configuration loaded from environment variables and defaults."""

from functools import lru_cache
import os
from pathlib import Path
import secrets
from typing import List

from pydantic import Field, PrivateAttr
from pydantic_settings import BaseSettings, SettingsConfigDict


# Resolve repository root (.../SIGHTGUARD-AI) regardless of working directory
PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = PROJECT_ROOT / "backend"
CACHE_ROOT = BACKEND_ROOT / "data" / "cache"
CACHE_ROOT.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(CACHE_ROOT / "matplotlib"))
os.environ.setdefault("TORCH_HOME", str(CACHE_ROOT / "torch"))
os.environ.setdefault("EASYOCR_MODULE_PATH", str(CACHE_ROOT / "easyocr"))


class Settings(BaseSettings):
    """Typed runtime settings for SIGHTGUARD AI."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application metadata
    app_name: str = "SIGHTGUARD AI"
    app_version: str = "1.0.0"
    app_env: str = "development"
    log_level: str = "INFO"
    log_format: str = "text"

    # Server & CORS
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173"

    # Database (pooled runtime URL + optional direct non-pooled URL for DDL migrations)
    database_url: str = f"sqlite:///{(BACKEND_ROOT / 'data' / 'sightguard.db').as_posix()}"
    direct_database_url: str = ""

    # Camera defaults
    camera_default_index: int = 0
    camera_width: int = 640
    camera_height: int = 480
    camera_fps: int = 15

    # Computer Vision & ML models
    yolo_model_path: str = ""
    ppe_model_path: str = ""
    pose_model_path: str = str((BACKEND_ROOT / "models" / "pose_landmarker_lite.task").as_posix())
    auto_download_pose_model: bool = False
    gru_model_path: str = str((BACKEND_ROOT / "models" / "activity_gru.pt").as_posix())
    detection_confidence_threshold: float = Field(default=0.40, ge=0.1, le=0.95)
    ocr_interval_seconds: float = Field(default=1.5, ge=0.2, le=30.0)

    # LLM Provider
    llm_provider: str = "local"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str = ""

    # Privacy-first defaults
    privacy_local_processing_only: bool = True
    privacy_continuous_recording: bool = False
    privacy_external_upload_allowed: bool = False
    evidence_dir: str = str((BACKEND_ROOT / "data" / "evidence").as_posix())
    ephemeral_filesystem: bool = False

    # Authentication & JWT
    jwt_secret_key: str = ""
    jwt_expire_minutes: int = Field(default=60, ge=5, le=1440)
    _ephemeral_dev_secret: str = PrivateAttr(default="")

    def get_jwt_secret(self) -> str:
        """Return configured JWT secret or an ephemeral CSPRNG secret in dev/test."""
        if self.jwt_secret_key and len(self.jwt_secret_key) >= 16:
            return self.jwt_secret_key
        if self.app_env.lower() == "production":
            raise RuntimeError(
                "JWT_SECRET_KEY must be set to a >=16 character secret in production."
            )
        if not self._ephemeral_dev_secret:
            self._ephemeral_dev_secret = secrets.token_urlsafe(32)
        return self._ephemeral_dev_secret

    @property
    def cors_origins_list(self) -> List[str]:
        """Parse comma-separated CORS origins cleanly."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def resolve_path(self, path_str: str) -> Path:
        """Resolve a configured relative path against the repository root."""
        p = Path(path_str)
        if not p.is_absolute():
            p = (PROJECT_ROOT / p).resolve()
        return p

    def _normalize_db_url(self, raw_url: str) -> str:
        """Normalize SQLite relative paths and map PostgreSQL URLs to psycopg v3."""
        url = (raw_url or "").strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        if url.startswith("sqlite:///"):
            raw_path = url[len("sqlite:///") :]
            if raw_path == ":memory:":
                return url
            db_path = self.resolve_path(raw_path)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{db_path.as_posix()}"
        return url

    @property
    def resolved_database_url(self) -> str:
        """Return normalized runtime database connection URL."""
        return self._normalize_db_url(self.database_url)

    @property
    def resolved_direct_database_url(self) -> str:
        """Return normalized direct connection URL for DDL migrations (falls back to runtime URL)."""
        raw = self.direct_database_url.strip() or self.database_url
        return self._normalize_db_url(raw)

    @property
    def is_ephemeral_filesystem(self) -> bool:
        """Detect free-tier ephemeral container filesystems where local disks do not persist."""
        return bool(self.ephemeral_filesystem or os.getenv("RENDER", "").lower() == "true")

    @property
    def resolved_evidence_dir(self) -> Path:
        """Return and ensure the evidence directory exists."""
        path = self.resolve_path(self.evidence_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def models_dir(self) -> Path:
        """Return and ensure local models directory exists."""
        path = BACKEND_ROOT / "models"
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    """Return cached singleton application settings."""
    return Settings()
