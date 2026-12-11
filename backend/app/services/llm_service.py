"""Qwen generation through Ollama's local chat API."""

from __future__ import annotations

import json
import time
from typing import Any, Iterator

import httpx

from app.config import get_config
from app.services.model_manager import ModelMissingError
from app.utils.logger import get_logger

logger = get_logger(__name__)


class LLMError(Exception):
    """Base LLM failure with a user-safe message."""


class LLMUnavailableError(LLMError):
    pass


class GenerationError(LLMError):
    pass


class LLMModelMissingError(LLMError):
    def __init__(self, model: str):
        self.model = model
        super().__init__(
            f"Local model '{model}' is not installed. Open Setup to download it, "
            "or choose an installed model in Settings."
        )


def _friendly_http_error(status_code: int, body: str, model: str) -> LLMError:
    lowered = body.lower()
    if status_code == 404:
        return LLMModelMissingError(model)
    if "memory" in lowered or "out of memory" in lowered:
        return GenerationError(
            "The local model ran out of memory. Close other applications or switch to "
            "the smaller qwen2.5:0.5b model in Settings."
        )
    if status_code == 400 and "context" in lowered:
        return GenerationError(
            "The conversation exceeded the model context window. Start a new chat "
            "or reduce Top K in Settings."
        )
    return GenerationError(f"Local generation failed (HTTP {status_code}). Please retry.")


def _build_options(settings: Any) -> dict[str, Any]:
    return {
        "temperature": settings.temperature,
        "num_ctx": settings.num_ctx,
        "num_predict": settings.num_predict,
        "top_p": 0.9,
        "repeat_penalty": 1.08,
    }


class LLMService:
    def __init__(
        self,
        base_url: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float | None = None,
    ):
        config = get_config()
        self.base_url = (base_url or config.ollama_base_url).rstrip("/")
        self.timeout = timeout or config.ollama_timeout
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            timeout=httpx.Timeout(
                connect=10.0,
                read=self.timeout,
                write=30.0,
                pool=30.0,
            ),
            transport=self._transport,
        )

    def generate(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        settings: Any,
    ) -> str:
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "keep_alive": "10m",
            "options": _build_options(settings),
        }
        started = time.perf_counter()
        try:
            with self._client() as client:
                response = client.post("/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise GenerationError(
                "The local model took too long to respond. Try a shorter question or "
                "the smaller qwen2.5:0.5b model."
            ) from exc
        except (httpx.HTTPError, OSError) as exc:
            raise LLMUnavailableError(
                "Ollama is not running or cannot be reached. Start Ollama and retry."
            ) from exc

        if response.status_code >= 400:
            raise _friendly_http_error(
                response.status_code, response.text[:800], model
            )

        try:
            payload_json = response.json()
            content = payload_json.get("message", {}).get("content", "")
        except (ValueError, AttributeError) as exc:
            raise GenerationError("Ollama returned an invalid chat response.") from exc

        content = (content or "").strip()
        if not content:
            raise GenerationError("The local model returned an empty answer.")
        logger.info(
            "Generated answer with %s in %.1fs (%s chars)",
            model,
            time.perf_counter() - started,
            len(content),
        )
        return content

    def stream_generate(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        settings: Any,
    ) -> Iterator[str]:
        """Yield generated text pieces from Ollama's NDJSON stream."""
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "keep_alive": "10m",
            "options": _build_options(settings),
        }
        try:
            with self._client() as client:
                with client.stream("POST", "/api/chat", json=payload) as response:
                    if response.status_code >= 400:
                        body = response.read().decode("utf-8", "replace")
                        raise _friendly_http_error(response.status_code, body, model)
                    for line in response.iter_lines():
                        if not line:
                            continue
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        if event.get("error"):
                            raise GenerationError(
                                "Local generation failed: " + str(event["error"])[:300]
                            )
                        piece = (event.get("message") or {}).get("content", "")
                        if piece:
                            yield piece
                        if event.get("done"):
                            break
        except LLMError:
            raise
        except httpx.TimeoutException as exc:
            raise GenerationError(
                "The local model took too long to respond. Try a shorter question."
            ) from exc
        except (httpx.HTTPError, OSError) as exc:
            raise LLMUnavailableError(
                "The connection to Ollama was lost. Start Ollama and retry."
            ) from exc
