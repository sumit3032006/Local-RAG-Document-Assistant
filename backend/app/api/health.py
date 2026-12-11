"""Lightweight system health endpoints used by the UI and launcher."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Request

from app.config import get_config
from app.database import models as db_models
from app.database.db import check_database
from app.deps import get_model_manager, get_vector_store
from app.schemas import HealthComponent, HealthResponse
from app.services.model_manager import (
    OLLAMA_WINDOWS_DOWNLOAD_URL,
    ModelManager,
    OllamaUnavailableError,
)
from app.services.vector_store import VectorStore, VectorStoreError

router = APIRouter(prefix="/api/health", tags=["system"])


def _app_uptime(request: Request) -> float:
    started = getattr(request.app.state, "started_at", time.monotonic())
    return round(time.monotonic() - started, 1)


@router.get("", response_model=HealthResponse)
def health(
    request: Request,
    manager: ModelManager = Depends(get_model_manager),
    vector_store: VectorStore = Depends(get_vector_store),
) -> HealthResponse:
    config = get_config()
    components: dict[str, HealthComponent] = {}

    database = check_database()
    components["database"] = HealthComponent(
        status="ok" if database.get("status") == "ok" else "error",
        message=database.get("message"),
        detail={k: v for k, v in database.items() if k != "message"},
    )

    try:
        vector_info = vector_store.get_index_info()
        components["vector_store"] = HealthComponent(
            status="ok",
            message=f"{vector_info.get('count', 0)} indexed chunks",
            detail=vector_info,
        )
    except VectorStoreError as exc:
        components["vector_store"] = HealthComponent(
            status="error", message=str(exc)
        )

    ollama_status = manager.model_status(config.generation_model)
    components["ollama"] = HealthComponent(
        status="ok" if ollama_status["server_running"] else "error",
        message=(
            "Ollama is running"
            if ollama_status["server_running"]
            else "Ollama is not running"
        ),
        detail=ollama_status,
    )

    embedding_status = manager.model_status(config.embedding_model)
    model_ok = bool(ollama_status["model_installed"])
    embedding_ok = bool(embedding_status["model_installed"])
    components["models"] = HealthComponent(
        status="ok" if model_ok and embedding_ok else "warning",
        message=(
            "Required models are installed"
            if model_ok and embedding_ok
            else "One or more required models are missing"
        ),
        detail={
            "generation_model": config.generation_model,
            "generation_installed": model_ok,
            "embedding_model": config.embedding_model,
            "embedding_installed": embedding_ok,
        },
    )

    backend = getattr(request.app.state, "backend_status", "ok")
    components["backend"] = HealthComponent(
        status="ok" if backend == "ok" else "error",
        message=f"Backend {config.app_version}",
    )

    if components["database"].status == "error" or components["vector_store"].status == "error":
        overall = "error"
    elif (
        components["ollama"].status != "ok"
        or components["models"].status != "ok"
        or components["backend"].status != "ok"
    ):
        overall = "degraded"
    else:
        overall = "ok"

    return HealthResponse(
        status=overall,
        app=config.app_name,
        version=config.app_version,
        uptime_seconds=_app_uptime(request),
        components=components,
    )


@router.get("/ollama")
def ollama_health(manager: ModelManager = Depends(get_model_manager)) -> dict:
    installed = manager.is_installed()
    running = manager.is_server_running()
    latency = manager.server_latency_ms() if running else None
    return {
        "status": "ok" if running else "error",
        "installed": installed,
        "running": running,
        "latency_ms": latency,
        "download_url": OLLAMA_WINDOWS_DOWNLOAD_URL,
        "message": (
            "Ollama is running"
            if running
            else (
                "Ollama is installed but not running"
                if installed
                else "Ollama is not installed"
            )
        ),
    }


@router.get("/models")
def models_health(manager: ModelManager = Depends(get_model_manager)) -> dict:
    config = get_config()
    try:
        installed = manager.list_models()
        installed_names = [item.name for item in installed]
        running = True
    except OllamaUnavailableError as exc:
        installed_names = []
        running = False
        message = str(exc) if not manager.is_server_running() else None
    else:
        message = None

    # Use the manager's matching semantics (handles implicit :latest tags).
    generation_present = manager.has_model(config.generation_model) if running else False
    fallback_present = manager.has_model(config.fallback_model) if running else False
    embedding_present = manager.has_model(config.embedding_model) if running else False

    required_ok = generation_present and embedding_present
    return {
        "status": "ok" if required_ok else ("warning" if running else "error"),
        "generation": {
            "name": config.generation_model,
            "installed": generation_present,
        },
        "fallback": {
            "name": config.fallback_model,
            "installed": fallback_present,
            "optional": True,
        },
        "embedding": {
            "name": config.embedding_model,
            "installed": embedding_present,
        },
        "installed_models": installed_names,
        "message": message,
    }


@router.get("/database")
def database_health(
    vector_store: VectorStore = Depends(get_vector_store),
) -> dict:
    sqlite = check_database()
    counts = db_models.count_documents()
    try:
        vector = vector_store.get_index_info()
        vector_status = "ok"
    except VectorStoreError as exc:
        vector = {"error": str(exc)}
        vector_status = "error"
    return {
        "status": "ok" if sqlite.get("status") == "ok" and vector_status == "ok" else "error",
        "sqlite": sqlite,
        "documents": counts,
        "vector_store": vector,
    }
