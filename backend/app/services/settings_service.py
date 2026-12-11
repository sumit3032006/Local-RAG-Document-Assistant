"""Persisted, validated runtime RAG settings."""

from __future__ import annotations

from typing import Any

from app.database import models as db_models
from app.schemas import RuntimeSettings, SettingsUpdate
from app.utils.logger import get_logger

logger = get_logger(__name__)


class SettingsService:
    def get(self) -> RuntimeSettings:
        stored = db_models.get_all_settings()
        allowed = set(RuntimeSettings.model_fields)
        candidate = {key: value for key, value in stored.items() if key in allowed}
        try:
            return RuntimeSettings(**candidate)
        except Exception:
            logger.warning(
                "Stored settings failed validation; falling back to safe defaults",
                exc_info=True,
            )
            return RuntimeSettings()

    def update(self, change: SettingsUpdate) -> RuntimeSettings:
        current = self.get()
        merged: dict[str, Any] = current.model_dump()
        merged.update(change.model_dump(exclude_none=True))
        # Validate before persisting anything.
        updated = RuntimeSettings(**merged)
        db_models.save_settings(updated.model_dump())
        logger.info("Runtime settings updated: %s", sorted(change.model_dump(exclude_none=True)))
        return updated


def is_setup_completed() -> bool:
    return bool(db_models.get_all_settings().get("setup_completed", False))


def mark_setup_completed(completed: bool = True) -> None:
    db_models.save_settings({"setup_completed": completed})
