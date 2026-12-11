"""Shared test fixtures.

Ollama is never required: unit tests use httpx.MockTransport, and API tests
override the RAG pipeline / model manager dependencies. Every test gets an
isolated SQLite + Chroma data directory.
"""

from __future__ import annotations

import os
import tempfile

# Must be set before importing the application settings.
os.environ.setdefault("LRA_DATA_DIR", tempfile.mkdtemp(prefix="lra-pytest-"))
os.environ.setdefault("LRA_OLLAMA_BASE_URL", "http://127.0.0.1:9")
os.environ.setdefault("LRA_OLLAMA_TIMEOUT", "10")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import reset_config_cache  # noqa: E402
from app.database.db import initialize_database  # noqa: E402
from app.deps import clear_dependency_caches  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setenv("LRA_DATA_DIR", str(data_dir))
    reset_config_cache()
    clear_dependency_caches()
    initialize_database()
    yield data_dir
    app.dependency_overrides.clear()
    clear_dependency_caches()
    reset_config_cache()


@pytest.fixture
def client(app_env):
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
