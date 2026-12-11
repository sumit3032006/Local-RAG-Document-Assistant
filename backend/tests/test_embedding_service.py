from __future__ import annotations

import json

import httpx
import pytest

from app.services import embedding_service as embedding_module
from app.services.embedding_service import (
    EmbeddingError,
    EmbeddingModelMissingError,
    EmbeddingService,
    EmbeddingUnavailableError,
    normalize_vector,
)


def _embed_transport(vectors):
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/api/embed"
        assert payload["model"] == "nomic-embed-text"
        return httpx.Response(200, json={"embeddings": vectors})

    return httpx.MockTransport(handler)


def test_embeddings_are_normalized_and_batched(monkeypatch):
    monkeypatch.setattr(embedding_module.time, "sleep", lambda *_: None)
    service = EmbeddingService(
        model="nomic-embed-text",
        base_url="http://ollama.test",
        transport=_embed_transport([[3.0, 4.0], [0.0, 2.0]]),
    )
    vectors = service.embed_texts(["alpha", "beta"], batch_size=8)
    assert vectors[0] == pytest.approx([0.6, 0.8])
    assert vectors[1] == pytest.approx([0.0, 1.0])


def test_missing_embedding_model_is_explicit():
    service = EmbeddingService(
        model="missing-model",
        base_url="http://ollama.test",
        transport=httpx.MockTransport(lambda request: httpx.Response(404)),
    )
    with pytest.raises(EmbeddingModelMissingError, match="not installed"):
        service.embed_query("hello")


def test_inconsistent_dimensions_are_rejected():
    service = EmbeddingService(
        model="nomic-embed-text",
        base_url="http://ollama.test",
        transport=_embed_transport([[1.0, 0.0], [1.0, 0.0, 0.0]]),
    )
    with pytest.raises(EmbeddingError, match="inconsistent"):
        service.embed_texts(["one", "two"])


def test_connection_failure_becomes_unavailable(monkeypatch):
    monkeypatch.setattr(embedding_module.time, "sleep", lambda *_: None)

    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    service = EmbeddingService(
        model="nomic-embed-text",
        base_url="http://ollama.test",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(EmbeddingUnavailableError, match="unavailable"):
        service.embed_query("hello")


def test_zero_vector_is_rejected():
    with pytest.raises(EmbeddingError, match="zero-length"):
        normalize_vector([0.0, 0.0, 0.0])
