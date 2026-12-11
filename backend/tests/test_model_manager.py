from __future__ import annotations

import json

import httpx
import pytest

from app.services.model_manager import (
    ModelManager,
    ModelMissingError,
    ModelPullError,
    OllamaUnavailableError,
)


def _tags_transport(names):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": name, "size": 100, "modified_at": "2026-01-01"}
                        for name in names
                    ]
                },
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_model_presence_handles_implicit_latest_tag():
    manager = ModelManager(
        base_url="http://ollama.test",
        transport=_tags_transport(["qwen2.5:1.5b", "nomic-embed-text:latest"]),
    )
    assert manager.has_model("qwen2.5:1.5b") is True
    assert manager.has_model("nomic-embed-text") is True
    assert manager.has_model("qwen2.5:0.5b") is False


def test_server_failure_is_reported_cleanly():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    manager = ModelManager(
        base_url="http://ollama.test", transport=httpx.MockTransport(handler)
    )
    assert manager.is_server_running() is False
    with pytest.raises(OllamaUnavailableError):
        manager.list_models()


def test_verify_generation_success_and_missing_model():
    def success(request):
        return httpx.Response(200, json={"response": "OK", "done": True})

    manager = ModelManager(
        base_url="http://ollama.test", transport=httpx.MockTransport(success)
    )
    result = manager.verify_generation("qwen2.5:1.5b")
    assert result["ok"] is True

    missing = ModelManager(
        base_url="http://ollama.test",
        transport=httpx.MockTransport(lambda request: httpx.Response(404)),
    )
    with pytest.raises(ModelMissingError):
        missing.verify_generation("qwen2.5:1.5b")


def test_pull_model_streams_documented_events():
    lines = (
        b'{"status":"pulling manifest"}\n'
        b'{"status":"downloading","completed":50,"total":100}\n'
        b'{"status":"success"}\n'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/pull"
        payload = json.loads(request.content)
        assert payload["model"] == "qwen2.5:1.5b"
        return httpx.Response(200, content=lines)

    manager = ModelManager(
        base_url="http://ollama.test", transport=httpx.MockTransport(handler)
    )
    events = list(manager.pull_model("qwen2.5:1.5b"))
    assert events[-1]["status"] == "success"
    assert events[1]["completed"] == 50


def test_pull_model_surfaces_registry_error():
    def handler(request):
        return httpx.Response(500, text="registry unavailable")

    manager = ModelManager(
        base_url="http://ollama.test", transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ModelPullError, match="HTTP 500"):
        list(manager.pull_model("qwen2.5:1.5b"))


def test_pull_model_network_failure_is_user_readable():
    def handler(request):
        raise httpx.ConnectError("offline", request=request)

    manager = ModelManager(
        base_url="http://ollama.test", transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ModelPullError, match="internet"):
        list(manager.pull_model("qwen2.5:1.5b"))
