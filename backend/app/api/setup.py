"""First-run setup checks and consented model downloads."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import sys
import time
from typing import Any, Iterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import get_config
from app.database import models as db_models
from app.database.db import check_database
from app.deps import (
    get_embedding_service,
    get_model_manager,
    get_settings_service,
    get_vector_store,
)
from app.schemas import RuntimeSettings
from app.services.embedding_service import EmbeddingError, EmbeddingService
from app.services.model_manager import (
    OLLAMA_WINDOWS_DOWNLOAD_URL,
    ModelManager,
    ModelPullError,
    OllamaError,
    OllamaUnavailableError,
)
from app.services.settings_service import SettingsService, mark_setup_completed
from app.services.vector_store import VectorStore, VectorStoreError
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/setup", tags=["setup"])


class PullModelsRequest(BaseModel):
    models: list[str] | None = Field(default=None, max_length=5)


class CompleteSetupRequest(BaseModel):
    verify_generation: bool = True


def _total_memory_gb() -> float | None:
    if os.name != "nt":
        return None

    class MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    try:
        status = MemoryStatusEx()
        status.dwLength = ctypes.sizeof(MemoryStatusEx)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return round(status.ullTotalPhys / (1024**3), 1)
    except Exception:
        logger.warning("Could not read total system memory", exc_info=True)
    return None


def _system_info() -> dict[str, Any]:
    config = get_config()
    try:
        usage = shutil.disk_usage(config.data_dir)
        disk_free_gb = round(usage.free / (1024**3), 1)
    except OSError:
        disk_free_gb = None
    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", ""),
        "cpu_count": os.cpu_count(),
        "memory_gb": _total_memory_gb(),
        "disk_free_gb": disk_free_gb,
        "recommended_disk_gb": 3,
    }


def _step(
    step_id: str,
    title: str,
    status: str,
    message: str,
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": step_id,
        "title": title,
        "status": status,
        "message": message,
        "detail": detail or {},
    }


def build_setup_status(
    *,
    manager: ModelManager,
    vector_store: VectorStore,
    settings_service: SettingsService,
) -> dict[str, Any]:
    config = get_config()
    settings = settings_service.get()
    stored = db_models.get_all_settings()
    system = _system_info()

    steps: list[dict[str, Any]] = []
    system_ok = bool(
        system["disk_free_gb"] is None or system["disk_free_gb"] >= 2.0
    ) and sys.version_info >= (3, 10)
    steps.append(
        _step(
            "system",
            "Checking system requirements",
            "ok" if system_ok else "error",
            (
                "System is ready for local inference"
                if system_ok
                else "At least 2 GB of free disk space and Python 3.10+ are required"
            ),
            system,
        )
    )

    installed = manager.is_installed()
    steps.append(
        _step(
            "ollama_install",
            "Checking Ollama installation",
            "ok" if installed else "error",
            (
                "Ollama is installed"
                if installed
                else "Ollama is not installed. Download the official installer."
            ),
            {"download_url": OLLAMA_WINDOWS_DOWNLOAD_URL},
        )
    )

    running = manager.is_server_running() if installed else False
    latency = manager.server_latency_ms() if running else None
    steps.append(
        _step(
            "ollama_server",
            "Checking Ollama server",
            "ok" if running else "error",
            (
                f"Ollama is running ({latency} ms)"
                if running
                else (
                    "Ollama is not running. Start it here or launch Ollama."
                    if installed
                    else "Install Ollama first."
                )
            ),
            {"installed": installed, "running": running, "latency_ms": latency},
        )
    )

    generation_installed = False
    embedding_installed = False
    fallback_installed = False
    installed_models: list[str] = []
    if running:
        try:
            installed_models = [item.name for item in manager.list_models()]
            generation_installed = manager.has_model(settings.generation_model)
            fallback_installed = manager.has_model(config.fallback_model)
            embedding_installed = manager.has_model(settings.embedding_model)
        except OllamaUnavailableError:
            running = False

    models_ok = generation_installed and embedding_installed
    missing = []
    if not generation_installed:
        missing.append(settings.generation_model)
    if not embedding_installed:
        missing.append(settings.embedding_model)
    steps.append(
        _step(
            "models",
            "Downloading required AI models",
            "ok" if models_ok else ("error" if running else "pending"),
            (
                "Qwen and the embedding model are installed"
                if models_ok
                else (
                    "Missing: " + ", ".join(missing)
                    if running
                    else "Start Ollama to check models"
                )
            ),
            {
                "generation": {
                    "name": settings.generation_model,
                    "installed": generation_installed,
                },
                "embedding": {
                    "name": settings.embedding_model,
                    "installed": embedding_installed,
                },
                "fallback": {
                    "name": config.fallback_model,
                    "installed": fallback_installed,
                    "optional": True,
                },
                "installed_models": installed_models,
            },
        )
    )

    vector_info: dict[str, Any]
    try:
        vector_info = vector_store.get_index_info()
        vector_status = "ok"
        vector_message = (
            f"Vector database ready ({vector_info.get('count', 0)} chunks)"
        )
    except VectorStoreError as exc:
        vector_info = {"error": str(exc)}
        vector_status = "error"
        vector_message = str(exc)
    steps.append(
        _step("vector_db", "Initializing vector database", vector_status, vector_message, vector_info)
    )

    database = check_database()
    steps.append(
        _step(
            "database",
            "Initializing application database",
            "ok" if database.get("status") == "ok" else "error",
            (
                "SQLite chat and document database ready"
                if database.get("status") == "ok"
                else str(database.get("message", "Database unavailable"))
            ),
            {
                "documents": database.get("documents", 0),
                "conversations": database.get("conversations", 0),
            },
        )
    )

    verified_model = stored.get("setup_verified_model")
    verified = bool(verified_model and verified_model == settings.generation_model)
    steps.append(
        _step(
            "generation",
            "Verifying AI generation",
            "ok" if verified else "pending",
            (
                f"Verified {settings.generation_model} can generate text"
                if verified
                else "A short generation test runs when setup completes"
            ),
            {"verified_model": verified_model},
        )
    )

    setup_completed = bool(stored.get("setup_completed", False))
    setup_skipped = bool(stored.get("setup_skipped", False))
    steps.append(
        _step(
            "complete",
            "Setup completed",
            "ok" if setup_completed else "pending",
            (
                "Setup is complete. You can start using the assistant."
                if setup_completed
                else "Complete setup to start asking questions"
            ),
            {"skipped": setup_skipped},
        )
    )

    all_ready = bool(
        system_ok
        and installed
        and running
        and models_ok
        and vector_status == "ok"
        and database.get("status") == "ok"
    )

    return {
        "setup_completed": setup_completed,
        "setup_skipped": setup_skipped,
        "all_ready": all_ready,
        "steps": steps,
        "system": system,
        "ollama": {
            "installed": installed,
            "running": running,
            "latency_ms": latency,
            "download_url": OLLAMA_WINDOWS_DOWNLOAD_URL,
        },
        "settings": settings.model_dump(),
        "models": {
            "generation": {
                "name": settings.generation_model,
                "installed": generation_installed,
            },
            "fallback": {
                "name": config.fallback_model,
                "installed": fallback_installed,
                "optional": True,
            },
            "embedding": {
                "name": settings.embedding_model,
                "installed": embedding_installed,
            },
        },
    }


@router.get("/status")
def setup_status(
    manager: ModelManager = Depends(get_model_manager),
    vector_store: VectorStore = Depends(get_vector_store),
    settings_service: SettingsService = Depends(get_settings_service),
) -> dict[str, Any]:
    return build_setup_status(
        manager=manager,
        vector_store=vector_store,
        settings_service=settings_service,
    )


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/pull-models", summary="Download missing models with progress (SSE)")
def pull_models(
    payload: PullModelsRequest,
    manager: ModelManager = Depends(get_model_manager),
    settings_service: SettingsService = Depends(get_settings_service),
) -> StreamingResponse:
    config = get_config()
    settings = settings_service.get()
    allowed = {
        settings.generation_model,
        config.fallback_model,
        settings.embedding_model,
    }
    requested = payload.models or [settings.generation_model, settings.embedding_model]
    requested = list(dict.fromkeys(item.strip() for item in requested if item.strip()))
    if not requested:
        raise HTTPException(status_code=400, detail="No models were requested.")
    invalid = [model for model in requested if model not in allowed]
    if invalid:
        raise HTTPException(
            status_code=400,
            detail="Only configured local models can be downloaded.",
        )

    def generator() -> Iterator[str]:
        if not manager.is_server_running():
            yield _sse(
                "error",
                {
                    "message": "Ollama is not running. Start Ollama, then retry the download.",
                    "recoverable": True,
                },
            )
            return

        total_models = len(requested)
        for model_index, model in enumerate(requested):
            try:
                if manager.has_model(model):
                    yield _sse(
                        "model_skipped",
                        {
                            "model": model,
                            "message": f"{model} is already installed.",
                            "overall_percent": round(
                                ((model_index + 1) / total_models) * 100, 1
                            ),
                        },
                    )
                    continue
            except OllamaUnavailableError as exc:
                yield _sse("error", {"message": str(exc), "recoverable": True})
                return

            yield _sse(
                "model_start",
                {
                    "model": model,
                    "message": f"Downloading {model}",
                    "model_index": model_index,
                    "total_models": total_models,
                },
            )

            last_percent = -1.0
            last_emit = 0.0
            try:
                for event in manager.pull_model(model):
                    status_text = str(event.get("status") or "Downloading")
                    completed = int(event.get("completed") or 0)
                    total = int(event.get("total") or 0)
                    percent = (completed / total * 100.0) if total else None
                    now = time.monotonic()
                    should_emit = (
                        percent is None
                        or last_percent < 0
                        or percent - last_percent >= 0.8
                        or status_text != "pulling manifest"
                        and now - last_emit >= 0.5
                    )
                    if not should_emit:
                        continue
                    last_emit = now
                    if percent is not None:
                        last_percent = percent
                    overall = (
                        (model_index + (percent or 0) / 100.0) / total_models * 100.0
                    )
                    yield _sse(
                        "progress",
                        {
                            "model": model,
                            "status": status_text,
                            "completed": completed,
                            "total": total,
                            "percent": round(percent, 1) if percent is not None else None,
                            "overall_percent": round(overall, 1),
                        },
                    )

                if not manager.has_model(model):
                    raise ModelPullError(
                        f"{model} did not appear in Ollama after the download."
                    )
                yield _sse(
                    "model_done",
                    {
                        "model": model,
                        "message": f"{model} installed successfully.",
                        "overall_percent": round(
                            ((model_index + 1) / total_models) * 100, 1
                        ),
                    },
                )
            except ModelPullError as exc:
                yield _sse(
                    "error",
                    {
                        "model": model,
                        "message": str(exc),
                        "recoverable": True,
                    },
                )
                return
            except OllamaUnavailableError as exc:
                yield _sse(
                    "error",
                    {
                        "model": model,
                        "message": str(exc),
                        "recoverable": True,
                    },
                )
                return

        yield _sse("complete", {"message": "Model setup finished."})

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@router.post("/start-ollama")
def start_ollama(manager: ModelManager = Depends(get_model_manager)) -> dict[str, Any]:
    try:
        manager.start_server()
    except OllamaUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "status": "ok",
        "message": "Ollama is running.",
        "running": True,
    }


@router.post("/verify")
def verify_generation(
    manager: ModelManager = Depends(get_model_manager),
    settings_service: SettingsService = Depends(get_settings_service),
) -> dict[str, Any]:
    settings = settings_service.get()
    try:
        result = manager.verify_generation(settings.generation_model)
    except OllamaError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    db_models.save_settings(
        {
            "setup_verified_model": settings.generation_model,
            "setup_verified_at": db_models.utc_now(),
        }
    )
    return {"status": "ok", "message": "Generation verified.", **result}


@router.post("/complete")
def complete_setup(
    payload: CompleteSetupRequest,
    manager: ModelManager = Depends(get_model_manager),
    settings_service: SettingsService = Depends(get_settings_service),
    vector_store: VectorStore = Depends(get_vector_store),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> dict[str, Any]:
    settings = settings_service.get()

    try:
        if not manager.is_server_running():
            manager.start_server()
    except OllamaUnavailableError as exc:
        raise HTTPException(
            status_code=409,
            detail=f"{exc} Official download: {OLLAMA_WINDOWS_DOWNLOAD_URL}",
        ) from exc

    if not manager.has_model(settings.generation_model):
        raise HTTPException(
            status_code=409,
            detail=(
                f"{settings.generation_model} is not installed. "
                "Download it in the model step first."
            ),
        )
    if not manager.has_model(settings.embedding_model):
        raise HTTPException(
            status_code=409,
            detail=(
                f"{settings.embedding_model} is not installed. "
                "Download it in the model step first."
            ),
        )

    try:
        probe = embedding_service.embed_query("setup verification")
        identity = vector_store.ensure_index(settings.embedding_model, len(probe))
    except (EmbeddingError, VectorStoreError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if payload.verify_generation:
        try:
            manager.verify_generation(settings.generation_model)
        except OllamaError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Generation verification failed: {exc}",
            ) from exc
        db_models.save_settings(
            {
                "setup_verified_model": settings.generation_model,
                "setup_verified_at": db_models.utc_now(),
            }
        )

    mark_setup_completed(True)
    db_models.save_settings({"setup_skipped": False})
    logger.info("First-run setup completed (vector index identity: %s)", identity)
    return {
        "status": "ok",
        "message": "Setup completed successfully.",
        "setup_completed": True,
        "vector_index": identity,
    }


@router.post("/skip")
def skip_setup() -> dict[str, Any]:
    mark_setup_completed(True)
    db_models.save_settings({"setup_skipped": True})
    logger.warning("Setup was skipped; AI features may be unavailable until models are installed")
    return {
        "status": "ok",
        "message": "Setup skipped. AI features will be unavailable until Ollama and models are ready.",
        "setup_completed": True,
        "setup_skipped": True,
    }
