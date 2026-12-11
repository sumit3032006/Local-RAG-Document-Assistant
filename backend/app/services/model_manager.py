"""Ollama lifecycle and model availability management.

The application never downloads a model at launch. Models are pulled only from
the first-run setup screen (or an explicit setup action) after user consent.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import httpx

from app.config import get_config
from app.utils.logger import get_logger

logger = get_logger(__name__)

OLLAMA_WINDOWS_DOWNLOAD_URL = "https://ollama.com/download/windows"
OLLAMA_INSTALLER_URL = "https://ollama.com/download/OllamaSetup.exe"
OFFICIAL_OLLAMA_HOST = "ollama.com"


class OllamaError(Exception):
    """Base class for Ollama-related failures with user-safe messages."""


class OllamaUnavailableError(OllamaError):
    """Ollama is not installed, not running, or unreachable."""


class ModelMissingError(OllamaError):
    def __init__(self, model: str, message: str | None = None):
        self.model = model
        super().__init__(
            message
            or f"Model '{model}' is not installed. Open Setup to download it."
        )


class ModelPullError(OllamaError):
    pass


@dataclass
class ModelInfo:
    name: str
    size_bytes: int
    modified_at: str | None
    digest: str | None


def _normalize_model_name(name: str) -> str:
    return name.strip().lower()


def _model_matches(requested: str, installed: str) -> bool:
    wanted = _normalize_model_name(requested)
    have = _normalize_model_name(installed)
    if wanted == have:
        return True
    # Ollama lists "name:latest" for tags requested without a tag.
    if ":" not in wanted and have == f"{wanted}:latest":
        return True
    return have.startswith(f"{wanted}:")


def find_ollama_executable() -> str | None:
    """Locate the Ollama CLI without assuming a PATH entry."""
    found = shutil.which("ollama")
    if found:
        return found

    candidates: list[Path] = []
    local_app_data = os.environ.get("LOCALAPPDATA")
    program_files = os.environ.get("ProgramFiles")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Programs" / "Ollama" / "ollama.exe")
    if program_files:
        candidates.append(Path(program_files) / "Ollama" / "ollama.exe")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


class ModelManager:
    def __init__(
        self,
        base_url: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ):
        config = get_config()
        self.base_url = (base_url or config.ollama_base_url).rstrip("/")
        self._transport = transport
        self._timeout = timeout

    # ----------------------------------------------------------------- status
    def _client(self, timeout: float | None = None) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            timeout=timeout if timeout is not None else self._timeout,
            transport=self._transport,
        )

    def is_installed(self) -> bool:
        return find_ollama_executable() is not None

    def is_server_running(self) -> bool:
        try:
            with self._client(timeout=3.0) as client:
                response = client.get("/api/tags")
            return response.status_code == 200
        except (httpx.HTTPError, OSError):
            return False

    def server_latency_ms(self) -> int | None:
        started = time.perf_counter()
        try:
            with self._client(timeout=3.0) as client:
                response = client.get("/api/tags")
            if response.status_code != 200:
                return None
            return int((time.perf_counter() - started) * 1000)
        except (httpx.HTTPError, OSError):
            return None

    def list_models(self) -> list[ModelInfo]:
        try:
            with self._client() as client:
                response = client.get("/api/tags")
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPStatusError as exc:
            raise OllamaUnavailableError(
                f"Ollama returned HTTP {exc.response.status_code} while listing models."
            ) from exc
        except (httpx.HTTPError, OSError, ValueError) as exc:
            raise OllamaUnavailableError(
                "Ollama is not running or cannot be reached. Start Ollama and retry."
            ) from exc

        models = []
        for item in payload.get("models", []):
            name = item.get("name") or item.get("model")
            if not name:
                continue
            models.append(
                ModelInfo(
                    name=name,
                    size_bytes=int(item.get("size") or 0),
                    modified_at=item.get("modified_at"),
                    digest=item.get("digest"),
                )
            )
        return models

    def has_model(self, model: str) -> bool:
        try:
            return any(_model_matches(model, item.name) for item in self.list_models())
        except OllamaUnavailableError:
            return False

    def model_status(self, model: str) -> dict[str, Any]:
        installed = self.is_installed()
        running = self.is_server_running()
        models: list[str] = []
        present = False
        if running:
            try:
                models = [item.name for item in self.list_models()]
                present = any(_model_matches(model, name) for name in models)
            except OllamaUnavailableError:
                running = False
        return {
            "ollama_installed": installed,
            "server_running": running,
            "model": model,
            "model_installed": present,
            "installed_models": models,
        }

    # ------------------------------------------------------------- lifecycle
    def start_server(self, wait_seconds: float = 30.0) -> bool:
        if self.is_server_running():
            return True
        executable = find_ollama_executable()
        if not executable:
            raise OllamaUnavailableError(
                "Ollama is not installed. Download the official Windows installer "
                "from https://ollama.com/download/windows and install it."
            )

        config = get_config()
        config.ensure_directories()
        log_path = config.logs_dir / "ollama.log"
        creation_flags = 0
        if os.name == "nt":
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        logger.info("Starting Ollama server using %s", executable)
        with open(log_path, "ab") as log_file:
            subprocess.Popen(
                [executable, "serve"],
                stdout=log_file,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                creationflags=creation_flags,
                close_fds=True,
            )

        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if self.is_server_running():
                logger.info("Ollama server is ready")
                return True
            time.sleep(0.5)
        raise OllamaUnavailableError(
            "Ollama was started but did not become ready in time. "
            f"See {log_path.name} in the logs folder for details."
        )

    # ------------------------------------------------------------- downloads
    def pull_model(self, model: str) -> Iterator[dict[str, Any]]:
        """Stream Ollama's documented pull API events (blocking generator)."""
        logger.info("Pulling Ollama model %s", model)
        timeout = httpx.Timeout(connect=10.0, read=None, write=60.0, pool=30.0)
        try:
            with httpx.Client(
                base_url=self.base_url,
                timeout=timeout,
                transport=self._transport,
            ) as client:
                with client.stream(
                    "POST", "/api/pull", json={"model": model, "stream": True}
                ) as response:
                    if response.status_code == 404:
                        raise ModelPullError(
                            f"Ollama could not find the model '{model}' in its registry."
                        )
                    if response.status_code >= 400:
                        text = response.read().decode("utf-8", "replace")[:400]
                        raise ModelPullError(
                            f"Model download failed (HTTP {response.status_code}): {text}"
                        )
                    for line in response.iter_lines():
                        if not line:
                            continue
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        if event.get("error"):
                            raise ModelPullError(str(event["error"]))
                        yield event
        except ModelPullError:
            raise
        except httpx.HTTPError as exc:
            raise ModelPullError(
                "Could not download the model. Check your internet connection and retry."
            ) from exc
        logger.info("Finished pulling model %s", model)

    def download_official_installer(self, destination: Path) -> Path:
        """Download the official Ollama installer after explicit user consent.

        Only the official `ollama.com` HTTPS endpoint is accepted. This is never
        called automatically at startup.
        """
        destination.parent.mkdir(parents=True, exist_ok=True)
        max_bytes = 500 * 1024 * 1024
        temp_path = destination.with_suffix(".download")
        try:
            with httpx.Client(
                follow_redirects=True,
                timeout=httpx.Timeout(connect=15.0, read=120.0, write=30.0, pool=30.0),
            ) as client:
                with client.stream("GET", OLLAMA_INSTALLER_URL) as response:
                    response.raise_for_status()
                    final_url = str(response.url)
                    if httpx.URL(final_url).host != OFFICIAL_OLLAMA_HOST:
                        raise ModelPullError(
                            "The Ollama download redirected to an untrusted host; aborted."
                        )
                    total = 0
                    with open(temp_path, "wb") as handle:
                        for chunk in response.iter_bytes(1024 * 256):
                            total += len(chunk)
                            if total > max_bytes:
                                raise ModelPullError(
                                    "The Ollama installer download exceeded the expected size."
                                )
                            handle.write(chunk)
            temp_path.replace(destination)
        except httpx.HTTPError as exc:
            temp_path.unlink(missing_ok=True)
            raise ModelPullError(
                "Could not download the Ollama installer. Check your connection and retry."
            ) from exc
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise

        logger.info("Downloaded official Ollama installer to %s", destination)
        return destination

    # --------------------------------------------------------------- checks
    def verify_generation(self, model: str) -> dict[str, Any]:
        """Run a tiny local generation to prove the model can answer."""
        started = time.perf_counter()
        try:
            with self._client(timeout=120.0) as client:
                response = client.post(
                    "/api/generate",
                    json={
                        "model": model,
                        "prompt": "Reply with the single word: OK",
                        "stream": False,
                        "options": {"num_predict": 4, "num_ctx": 512},
                    },
                )
        except (httpx.HTTPError, OSError) as exc:
            raise OllamaUnavailableError(
                "Ollama is not reachable. Start Ollama and retry."
            ) from exc

        if response.status_code == 404:
            raise ModelMissingError(model)
        if response.status_code >= 400:
            raise OllamaError(
                f"Local generation test failed with HTTP {response.status_code}."
            )
        try:
            content = response.json().get("response", "")
        except ValueError as exc:
            raise OllamaError("Ollama returned an invalid generation response.") from exc
        elapsed = int((time.perf_counter() - started) * 1000)
        if not content.strip():
            raise OllamaError("The model responded but produced no text.")
        return {"ok": True, "model": model, "latency_ms": elapsed}
