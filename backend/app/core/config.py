"""Application settings, loaded from environment variables (prefix ``LIPSYNC_``) or ``.env``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.model_catalog import MODEL_CATALOG

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_VAR_DIR = REPO_ROOT / "var"
DEFAULT_DATABASE_URL = f"sqlite:///{DEFAULT_VAR_DIR / 'lipsync.db'}"
MIN_PRODUCTION_TOKEN_LENGTH = 32
_PLACEHOLDER_TOKENS = frozenset({"change-me", "changeme", "replace-me"})
_MB = 1024 * 1024

Environment = Literal["development", "test", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    """All runtime configuration. Secrets are ``SecretStr`` so they never appear in reprs."""

    model_config = SettingsConfigDict(
        env_prefix="LIPSYNC_",
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Singing Lip-Sync Platform"
    environment: Environment = "development"
    log_level: LogLevel = "INFO"
    log_json: bool = True

    api_token: SecretStr
    # Signs short-lived file URLs (browser playback, GPU worker transfers).
    signing_secret: SecretStr
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    # Base URL that browsers and GPU workers use to reach this API (a tunnel URL for Colab).
    public_base_url: str = "http://localhost:8000"
    # Base URL for file links given to GPU workers. Empty = the address the worker used to
    # reach the API (works with a changing tunnel URL, e.g. Cloudflare quick tunnels).
    worker_base_url: str | None = None
    signed_url_ttl_seconds: int = Field(default=3600, ge=60)

    database_url: str = DEFAULT_DATABASE_URL
    storage_root: Path = DEFAULT_VAR_DIR / "storage"
    scratch_root: Path = DEFAULT_VAR_DIR / "scratch"

    ffmpeg_binary: str = "ffmpeg"
    ffprobe_binary: str = "ffprobe"

    max_video_bytes: int = Field(default=500 * _MB, gt=0)
    max_audio_bytes: int = Field(default=100 * _MB, gt=0)
    max_generated_bytes: int = Field(default=2048 * _MB, gt=0)
    max_media_duration_seconds: float = Field(default=180.0, gt=0)
    # Uploads up to 4K are accepted; larger videos are scaled down for processing.
    max_video_long_side: int = Field(default=3840, gt=0)
    max_video_short_side: int = Field(default=2160, gt=0)
    processing_max_long_side: int = Field(default=1920, ge=64)
    processing_max_short_side: int = Field(default=1080, ge=64)
    min_video_fps: float = Field(default=15.0, gt=0)

    # Face detection (OpenCV YuNet, MIT licence; downloaded by `make models`)
    face_model_path: Path = DEFAULT_VAR_DIR / "models" / "face_detection_yunet_2023mar.onnx"
    face_detection_fps: float = Field(default=2.0, gt=0, le=10)
    face_detection_width: int = Field(default=640, ge=160)
    face_score_threshold: float = Field(default=0.75, gt=0, lt=1)
    min_face_px: int = Field(default=96, gt=0)

    # Processing
    processing_fps: int = Field(default=25, ge=10, le=60)
    face_crop_size: int = Field(default=512, ge=128)

    enabled_models: list[str] = Field(default_factory=lambda: ["musetalk"])
    default_model: str = "musetalk"

    worker_lease_seconds: int = Field(default=120, ge=30)
    worker_heartbeat_seconds: int = Field(default=10, ge=1, le=60)
    cpu_claim_seconds: int = Field(default=120, ge=30)
    cpu_poll_seconds: float = Field(default=1.0, gt=0)
    upload_retention_hours: int = Field(default=24, ge=1)
    output_retention_hours: int = Field(default=168, ge=1)

    @property
    def api_docs_enabled(self) -> bool:
        """Interactive API docs are served outside production only."""
        return self.environment != "production"

    @model_validator(mode="after")
    def _validate(self) -> Self:
        token = self.api_token.get_secret_value()
        if not token.strip():
            raise ValueError("LIPSYNC_API_TOKEN must not be empty")
        if self.environment == "production" and (
            token.lower() in _PLACEHOLDER_TOKENS or len(token) < MIN_PRODUCTION_TOKEN_LENGTH
        ):
            raise ValueError(
                "LIPSYNC_API_TOKEN must be a random value of at least "
                f"{MIN_PRODUCTION_TOKEN_LENGTH} characters in production"
            )
        secret = self.signing_secret.get_secret_value()
        if len(secret) < MIN_PRODUCTION_TOKEN_LENGTH and self.environment == "production":
            raise ValueError(
                f"LIPSYNC_SIGNING_SECRET must be at least {MIN_PRODUCTION_TOKEN_LENGTH} "
                "characters in production"
            )
        if not secret.strip():
            raise ValueError("LIPSYNC_SIGNING_SECRET must not be empty")
        if not self.enabled_models:
            raise ValueError("LIPSYNC_ENABLED_MODELS must list at least one model")
        if self.environment == "production":
            dev_only = [
                m
                for m in self.enabled_models
                if MODEL_CATALOG.get(m, None) and MODEL_CATALOG[m].development_only
            ]
            if dev_only:
                raise ValueError(f"development-only model(s) enabled in production: {dev_only}")
        unknown = [name for name in self.enabled_models if name not in MODEL_CATALOG]
        if unknown:
            raise ValueError(f"unknown model(s) in LIPSYNC_ENABLED_MODELS: {', '.join(unknown)}")
        if self.default_model not in self.enabled_models:
            raise ValueError("LIPSYNC_DEFAULT_MODEL must be one of LIPSYNC_ENABLED_MODELS")
        return self


class ConfigurationError(RuntimeError):
    """Settings are missing or invalid. The message says which variables to fix."""


def load_settings(env_file: Path | None = REPO_ROOT / ".env") -> Settings:
    """Load settings from the environment and ``env_file``, with a readable error on failure.

    The error lists variable names and problems only, never the submitted values (which
    may be secrets).
    """
    try:
        return Settings(_env_file=env_file)
    except ValidationError as exc:
        problems = []
        for error in exc.errors():
            field = ".".join(str(part) for part in error["loc"])
            name = f"LIPSYNC_{field.upper()}" if field else "Settings"
            problems.append(f"  - {name}: {error['msg']}")
        raise ConfigurationError(
            "Invalid configuration. Copy .env.example to .env in the project root "
            "(or set environment variables) and fix:\n" + "\n".join(problems)
        ) from None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings once. Tests build ``Settings`` directly instead."""
    return load_settings()
