"""FastAPI application entry point for Local RAG Document Assistant."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import chat, documents, health, lifecycle, settings, setup, upload
from app.config import PROJECT_ROOT, get_config
from app.database.db import initialize_database
from app.utils.logger import get_logger, setup_logging

logger = get_logger(__name__)

FRONTEND_DIST = (PROJECT_ROOT / "frontend" / "dist").resolve()


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = get_config()
    setup_logging()
    config.ensure_directories()
    app.state.started_at = time.monotonic()
    app.state.backend_status = "ok"

    try:
        initialize_database()
    except Exception:
        logger.exception("SQLite initialization failed")
        app.state.backend_status = "error"

    # Opening Chroma at startup surfaces permission/corruption problems early,
    # but a damaged vector DB must not prevent the health endpoint from loading.
    try:
        from app.deps import get_vector_store

        get_vector_store()
    except Exception:
        logger.exception("Vector database initialization failed")
        app.state.backend_status = "error"

    logger.info("%s %s started", config.app_name, config.app_version)
    try:
        yield
    finally:
        logger.info("Backend shutting down")


app = FastAPI(
    title="Local RAG Document Assistant API",
    description=(
        "Local document question answering with Ollama, Qwen 2.5 and ChromaDB. "
        "No cloud AI services are used."
    ),
    version=get_config().app_version,
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

config = get_config()
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    if not request.url.path.startswith("/api/docs"):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self' http://127.0.0.1:* http://localhost:*; "
            "font-src 'self'; object-src 'none'; frame-ancestors 'none'",
        )
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    location = ".".join(str(part) for part in first.get("loc", []) if part != "body")
    message = first.get("msg", "Invalid request")
    detail = f"{location}: {message}" if location else message
    return JSONResponse(status_code=422, content={"detail": detail})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error for %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected backend error occurred. Check the logs."},
    )


app.include_router(upload.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(settings.router)
app.include_router(health.router)
app.include_router(setup.router)
app.include_router(lifecycle.router)


@app.get("/api", include_in_schema=False)
def api_root() -> dict:
    return {
        "name": get_config().app_name,
        "version": get_config().app_version,
        "docs": "/api/docs",
        "local_only": True,
    }


if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/", include_in_schema=False)
    def serve_index():
        index = FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return JSONResponse(
            status_code=503,
            content={"detail": "Frontend build not found. Run the launcher setup."},
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith(("api/", "api")):
            return JSONResponse(status_code=404, content={"detail": "Not found."})

        candidate = (FRONTEND_DIST / full_path).resolve()
        try:
            candidate.relative_to(FRONTEND_DIST)
        except ValueError:
            return JSONResponse(status_code=404, content={"detail": "Not found."})

        if candidate.is_file():
            return FileResponse(candidate)
        index = FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return JSONResponse(status_code=404, content={"detail": "Not found."})

else:

    @app.get("/", include_in_schema=False)
    def development_root() -> JSONResponse:
        return JSONResponse(
            status_code=200,
            content={
                "message": "Backend running. Build the frontend or use the Vite dev server.",
                "docs": "/api/docs",
            },
        )


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=config.host,
        port=config.port,
        reload=False,
        log_level=config.log_level.lower(),
    )
