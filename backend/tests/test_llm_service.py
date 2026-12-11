from __future__ import annotations

import json

import httpx
import pytest

from app.schemas import RuntimeSettings
from app.services.llm_service import (
    GenerationError,
    LLMModelMissingError,
    LLMService,
    LLMUnavailableError,
)


def _service(handler, timeout=10):
    return LLMService(
        base_url="http://ollama.test",
        transport=httpx.MockTransport(handler),
        timeout=timeout,
    )


def test_generate_uses_local_chat_api():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200, json={"message": {"content": " A grounded answer. "}, "done": True}
        )

    service = _service(handler)
    answer = service.generate(
        [{"role": "user", "content": "hello"}],
        model="qwen2.5:1.5b",
        settings=RuntimeSettings(),
    )
    assert answer == "A grounded answer."
    assert captured["path"] == "/api/chat"
    assert captured["payload"]["stream"] is False
    assert captured["payload"]["model"] == "qwen2.5:1.5b"
    assert captured["payload"]["options"]["num_ctx"] == 4096


def test_missing_model_has_actionable_error():
    service = _service(lambda request: httpx.Response(404, json={"error": "not found"}))
    with pytest.raises(LLMModelMissingError, match="Setup"):
        service.generate([], model="qwen2.5:1.5b", settings=RuntimeSettings())


def test_unreachable_ollama_raises_unavailable():
    def handler(request):
        raise httpx.ConnectError("connection refused", request=request)

    service = _service(handler)
    with pytest.raises(LLMUnavailableError, match="Ollama"):
        service.generate([], model="qwen2.5:1.5b", settings=RuntimeSettings())


def test_out_of_memory_error_is_explained():
    service = _service(
        lambda request: httpx.Response(500, text="model failed: out of memory")
    )
    with pytest.raises(GenerationError, match="out of memory"):
        service.generate([], model="qwen2.5:1.5b", settings=RuntimeSettings())


def test_empty_generation_is_rejected():
    service = _service(lambda request: httpx.Response(200, json={"message": {"content": ""}}))
    with pytest.raises(GenerationError, match="empty"):
        service.generate([], model="qwen2.5:1.5b", settings=RuntimeSettings())


def test_stream_generate_yields_tokens():
    body = (
        b'{"message":{"content":"Hello "},"done":false}\n'
        b'{"message":{"content":"world"},"done":true}\n'
    )
    service = _service(lambda request: httpx.Response(200, content=body))
    pieces = list(
        service.stream_generate(
            [], model="qwen2.5:1.5b", settings=RuntimeSettings()
        )
    )
    assert "".join(pieces) == "Hello world"


def test_stream_missing_model_raises():
    service = _service(lambda request: httpx.Response(404, text="model not found"))
    with pytest.raises(LLMModelMissingError):
        list(
            service.stream_generate(
                [], model="qwen2.5:1.5b", settings=RuntimeSettings()
            )
        )
