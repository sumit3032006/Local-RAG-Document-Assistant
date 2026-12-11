"""Application configuration.

Configuration is environment-driven.  The launcher sets ``LRA_DATA_DIR`` so an
installed copy stores user documents, SQLite history and Chroma data outside the
program-files installation directory (preserved across upgrades).
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class AppConfig(BaseSettings):
    """Runtime configuration loaded from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_prefix="LRA_",
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Local RAG Document Assistant"
    app_version: str = "1.0.0"
    host: str = "127.0.0.1"
    port: int = 8000

    data_dir: Path = Field(
        default_factory=lambda: Path(
            os.environ.get("LRA_DATA_DIR", str(PROJECT_ROOT / "data"))
        ).expanduser().resolve()
    )
    log_level: str = "INFO"

    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_timeout: float = 300.0

    generation_model: str = "qwen2.5:1.5b"
    fallback_model: str = "qwen2.5:0.5b"
    embedding_model: str = "nomic-embed-text"

    max_upload_mb: int = 25
    max_extracted_chars: int = 4_000_000
    max_pdf_pages: int = 1000

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("log_level")
    @classmethod
    def _valid_log_level(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            return "INFO"
        return normalized

    # ------------------------------------------------------------------ paths
    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def chroma_dir(self) -> Path:
        return self.data_dir / "chroma_db"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def log_path(self) -> Path:
        return self.logs_dir / "app.log"

    def ensure_directories(self) -> None:
        """Create all persistent directories. Safe to call repeatedly."""
        for directory in (self.data_dir, self.uploads_dir, self.chroma_dir, self.logs_dir):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    config = AppConfig()
    config.ensure_directories()
    return config


def reset_config_cache() -> None:
    """Testing helper: forget the cached configuration."""
    get_config.cache_clear()
