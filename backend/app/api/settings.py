"""RAG settings API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.config import get_config
from app.deps import get_settings_service, get_vector_store
from app.schemas import (
    ALLOWED_GENERATION_MODELS,
    RuntimeSettings,
    SettingsResponse,
    SettingsUpdate,
)
from app.services.settings_service import SettingsService
from app.services.vector_store import VectorStore, VectorStoreError
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/settings", tags=["settings"])


def build_settings_response(
    settings: RuntimeSettings, vector_store: VectorStore
) -> SettingsResponse:
    config = get_config()
    try:
        index_info = vector_store.get_index_info()
    except VectorStoreError as exc:
        index_info = {"exists": False, "count": 0, "error": str(exc)}

    indexed_model = index_info.get("embedding_model")
    reindex_required = bool(
        index_info.get("count", 0) > 0
        and indexed_model
        and indexed_model != settings.embedding_model
    )

    options = {
        "generation_models": [
            {
                "value": "qwen2.5:1.5b",
                "label": "Qwen 2.5 1.5B (recommended)",
                "description": "Best answer quality for CPU use.",
            },
            {
                "value": "qwen2.5:0.5b",
                "label": "Qwen 2.5 0.5B (faster, lower memory)",
                "description": "Fallback model. Less detailed and less reliable.",
            },
        ],
        "embedding_models": [
            {
                "value": "nomic-embed-text",
                "label": "Nomic Embed Text",
                "description": "768-dimension local embeddings.",
            }
        ],
        "fallback_model": config.fallback_model,
        "allowed_generation_models": list(ALLOWED_GENERATION_MODELS),
        "limits": {
            "chunk_size": {"min": 100, "max": 2000},
            "chunk_overlap": {"min": 0, "max": 500},
            "top_k": {"min": 1, "max": 12},
            "relevance_threshold": {"min": -1.0, "max": 1.0},
            "temperature": {"min": 0.0, "max": 1.5},
            "num_ctx": {"min": 1024, "max": 8192},
            "num_predict": {"min": 64, "max": 2048},
        },
        "max_upload_mb": config.max_upload_mb,
        "supported_extensions": [".pdf", ".docx", ".txt", ".md"],
    }

    return SettingsResponse(
        settings=settings,
        options=options,
        embedding_index=index_info,
        reindex_required=reindex_required,
    )


@router.get("", response_model=SettingsResponse)
def get_settings(
    service: SettingsService = Depends(get_settings_service),
    vector_store: VectorStore = Depends(get_vector_store),
) -> SettingsResponse:
    return build_settings_response(service.get(), vector_store)


@router.put("", response_model=SettingsResponse)
def update_settings(
    payload: SettingsUpdate,
    service: SettingsService = Depends(get_settings_service),
    vector_store: VectorStore = Depends(get_vector_store),
) -> SettingsResponse:
    try:
        updated = service.update(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    logger.info("Settings saved")
    return build_settings_response(updated, vector_store)
