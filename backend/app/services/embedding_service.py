"""Embedding generation through Ollama, with batching and normalization."""

from __future__ import annotations

import math
import time
from typing import Any

import httpx

from app.config import get_config
from app.services.model_manager import OllamaError, OllamaUnavailableError
from app.utils.logger import get_logger

logger = get_logger(__name__)


class EmbeddingError(Exception):
    """Base embedding failure with a user-safe message."""


class EmbeddingModelMissingError(EmbeddingError):
    pass


class EmbeddingUnavailableError(EmbeddingError):
    pass


def normalize_vector(vector: list[float]) -> list[float]:
    """L2-normalize a vector; Chroma uses cosine distance."""
    if not vector:
        raise EmbeddingError("Embedding model returned an empty vector.")
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in vector):
        raise EmbeddingError("Embedding model returned invalid numeric values.")
    norm = math.sqrt(sum(float(value) * float(value) for value in vector))
    if norm <= 1e-12:
        raise EmbeddingError("Embedding model returned a zero-length vector.")
    return [float(value) / norm for value in vector]


class EmbeddingService:
    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float | None = None,
    ):
        config = get_config()
        self.model = model or config.embedding_model
        self.base_url = (base_url or config.ollama_base_url).rstrip("/")
        self.timeout = timeout or config.ollama_timeout
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            timeout=self.timeout,
            transport=self._transport,
        )

    def _request_embeddings(self, texts: list[str]) -> list[list[float]]:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                with self._client() as client:
                    response = client.post(
                        "/api/embed", json={"model": self.model, "input": texts}
                    )
                if response.status_code == 404:
                    raise EmbeddingModelMissingError(
                        f"Embedding model '{self.model}' is not installed. "
                        "Open Setup to download it."
                    )
                if response.status_code >= 500 and attempt < 2:
                    last_error = EmbeddingUnavailableError(
                        f"Ollama embedding request failed (HTTP {response.status_code})."
                    )
                    time.sleep(1.5 * (attempt + 1))
                    continue
                if response.status_code >= 400:
                    raise EmbeddingUnavailableError(
                        f"Ollama could not generate embeddings (HTTP {response.status_code})."
                    )
                payload = response.json()
                embeddings = payload.get("embeddings")
                if isinstance(embeddings, list) and embeddings:
                    return embeddings
                raise EmbeddingError("Ollama returned an unexpected embedding response.")
            except (EmbeddingModelMissingError, EmbeddingError):
                raise
            except (httpx.HTTPError, OSError, ValueError) as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue

        raise EmbeddingUnavailableError(
            "Ollama is unavailable for embeddings. Start Ollama and try again."
        ) from last_error

    def _request_single_legacy(self, text: str) -> list[float]:
        """Compatibility path for Ollama versions without /api/embed."""
        try:
            with self._client() as client:
                response = client.post(
                    "/api/embeddings", json={"model": self.model, "prompt": text}
                )
        except (httpx.HTTPError, OSError) as exc:
            raise EmbeddingUnavailableError(
                "Ollama is unavailable for embeddings. Start Ollama and try again."
            ) from exc
        if response.status_code == 404:
            raise EmbeddingModelMissingError(
                f"Embedding model '{self.model}' is not installed. "
                "Open Setup to download it."
            )
        if response.status_code >= 400:
            raise EmbeddingUnavailableError(
                f"Ollama could not generate embeddings (HTTP {response.status_code})."
            )
        try:
            embedding = response.json().get("embedding")
        except ValueError as exc:
            raise EmbeddingError("Ollama returned invalid embedding data.") from exc
        if not isinstance(embedding, list) or not embedding:
            raise EmbeddingError("Ollama returned an empty embedding.")
        return embedding

    def embed_texts(
        self,
        texts: list[str],
        *,
        batch_size: int = 16,
        progress_callback: Any | None = None,
    ) -> list[list[float]]:
        if not texts:
            return []
        all_vectors: list[list[float]] = []
        total = len(texts)
        dimension: int | None = None

        for offset in range(0, total, max(1, batch_size)):
            batch = texts[offset : offset + max(1, batch_size)]
            try:
                raw_vectors = self._request_embeddings(batch)
            except EmbeddingModelMissingError:
                raise
            except EmbeddingError:
                # Retry individually only for ambiguous response errors.
                raw_vectors = []
                for text in batch:
                    raw_vectors.append(self._request_single_legacy(text))

            if len(raw_vectors) != len(batch):
                raise EmbeddingError(
                    "Embedding count did not match the number of text chunks."
                )

            for vector in raw_vectors:
                normalized = normalize_vector(vector)
                if dimension is None:
                    dimension = len(normalized)
                    if dimension <= 0 or dimension > 16_384:
                        raise EmbeddingError(
                            f"Embedding model returned an unexpected dimension ({dimension})."
                        )
                elif len(normalized) != dimension:
                    raise EmbeddingError(
                        "Embedding model returned inconsistent vector dimensions."
                    )
                all_vectors.append(normalized)

            if progress_callback:
                progress_callback(min(offset + len(batch), total), total)

        logger.info("Generated %s embeddings with %s", len(all_vectors), self.model)
        return all_vectors

    def embed_query(self, text: str) -> list[float]:
        cleaned = text.strip()
        if not cleaned:
            raise EmbeddingError("Cannot embed an empty question.")
        return self.embed_texts([cleaned])[0]


class UnavailableEmbeddingService:
    """Used for tests / health checks where a provider is intentionally absent."""

    def embed_texts(self, texts: list[str], **_: Any) -> list[list[float]]:
        raise EmbeddingUnavailableError("Embedding service is not configured.")

    def embed_query(self, text: str) -> list[float]:
        raise EmbeddingUnavailableError("Embedding service is not configured.")
