from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.deps import get_model_manager, get_rag_pipeline
from app.main import app
from app.rag.pipeline import RAGAnswer, RAGSource, PreparedRAG
from app.rag.prompts import NO_CONTEXT_ANSWER
from app.services.llm_service import LLMUnavailableError


class FakePipeline:
    def __init__(self, answer_text="Grounded answer.", sources=None, error=None):
        self.answer_text = answer_text
        self.sources = sources or []
        self.error = error

    def answer(self, question, *, conversation_id=None, document_ids=None):
        if self.error:
            raise self.error
        return RAGAnswer(
            answer=self.answer_text,
            sources=self.sources,
            model="qwen2.5:1.5b",
            latency_ms=42,
        )


def _source() -> RAGSource:
    return RAGSource(
        index=1,
        chunk_id="chunk-1",
        document_id="doc-1",
        document_name="notes.txt",
        file_type="txt",
        page_number=None,
        excerpt="The answer comes from this passage.",
        similarity=0.81,
    )


def _override_pipeline(pipeline):
    app.dependency_overrides[get_rag_pipeline] = lambda: pipeline


def _upload(client, name="notes.txt", content=b"Document content for testing.", ):
    return client.post(
        "/api/documents/upload",
        files={"file": (name, content, "text/plain")},
    )


def test_upload_validation_and_duplicate_detection(client, monkeypatch):
    from app.rag import ingestion

    monkeypatch.setattr(
        ingestion,
        "process_document",
        lambda document_id: __import__(
            "app.database.models", fromlist=["x"]
        ).update_document(document_id, status="ready", progress=100, chunk_count=1),
    )

    unsupported = client.post(
        "/api/documents/upload",
        files={"file": ("virus.exe", b"nope", "application/octet-stream")},
    )
    assert unsupported.status_code == 400

    first = _upload(client)
    assert first.status_code == 201
    uploaded = first.json()["document"]
    assert uploaded["filename"] == "notes.txt"
    assert uploaded["status"] == "uploaded"

    # Background indexing runs after the upload response is sent.
    document = client.get(f"/api/documents/{uploaded['id']}").json()
    assert document["status"] == "ready"
    assert document["chunk_count"] == 1

    duplicate = _upload(client)
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["document"]["id"] == document["id"]

    listed = client.get("/api/documents")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    missing = client.get("/api/documents/not-a-real-id")
    assert missing.status_code == 404

    deleted = client.delete(f"/api/documents/{document['id']}")
    assert deleted.status_code == 200
    assert client.get("/api/documents").json()["total"] == 0


def test_upload_size_validation_is_explicit(client):
    from app.utils.validators import ValidationError, validate_size

    with pytest.raises(ValidationError, match="maximum"):
        validate_size(26 * 1024 * 1024, 25)


def test_settings_get_update_and_validation(client):
    response = client.get("/api/settings")
    assert response.status_code == 200
    data = response.json()
    assert data["settings"]["generation_model"] == "qwen2.5:1.5b"
    assert data["options"]["fallback_model"] == "qwen2.5:0.5b"
    assert data["reindex_required"] is False

    updated = client.put("/api/settings", json={"temperature": 0.4, "top_k": 6})
    assert updated.status_code == 200
    assert updated.json()["settings"]["temperature"] == 0.4
    assert updated.json()["settings"]["top_k"] == 6

    invalid = client.put(
        "/api/settings", json={"chunk_size": 100, "chunk_overlap": 100}
    )
    assert invalid.status_code == 422

    unknown = client.put("/api/settings", json={"hacked": True})
    assert unknown.status_code == 422


def test_chat_persists_messages_and_sources(client):
    _override_pipeline(FakePipeline(sources=[_source()]))

    response = client.post(
        "/api/chat/ask", json={"question": "What does the document say?"}
    )
    assert response.status_code == 200
    payload = response.json()
    conversation_id = payload["conversation_id"]
    assert payload["assistant_message"]["content"] == "Grounded answer."
    assert payload["assistant_message"]["sources"][0]["document_name"] == "notes.txt"

    history = client.get("/api/chat/history")
    assert history.status_code == 200
    assert len(history.json()) == 1

    detail = client.get(f"/api/chat/history/{conversation_id}")
    assert detail.status_code == 200
    messages = detail.json()["messages"]
    assert [message["role"] for message in messages] == ["user", "assistant"]

    renamed = client.patch(
        f"/api/chat/history/{conversation_id}", json={"title": "Renamed chat"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Renamed chat"

    deleted = client.delete(f"/api/chat/history/{conversation_id}")
    assert deleted.status_code == 200
    assert client.get("/api/chat/history").json() == []


def test_chat_no_context_behaviour(client):
    _override_pipeline(FakePipeline(answer_text=NO_CONTEXT_ANSWER))
    response = client.post("/api/chat/ask", json={"question": "Unrelated question?"})
    assert response.status_code == 200
    assert response.json()["assistant_message"]["content"] == NO_CONTEXT_ANSWER
    assert response.json()["assistant_message"]["sources"] == []


def test_chat_invalid_conversation_and_selection(client):
    _override_pipeline(FakePipeline())
    missing = client.post(
        "/api/chat/ask",
        json={"question": "Hi", "conversation_id": "does-not-exist"},
    )
    assert missing.status_code == 404

    invalid_selection = client.post(
        "/api/chat/ask",
        json={"question": "Hi", "document_ids": ["bad-id"]},
    )
    assert invalid_selection.status_code == 400


def test_chat_llm_failure_returns_503_and_cleans_empty_conversation(client):
    _override_pipeline(
        FakePipeline(error=LLMUnavailableError("Ollama is not running."))
    )
    response = client.post("/api/chat/ask", json={"question": "What is this?"})
    assert response.status_code == 503
    assert "Ollama" in response.json()["detail"]
    assert client.get("/api/chat/history").json() == []


def test_runtime_control_invokes_registered_callback():
    from app import runtime_control

    calls = []
    runtime_control.register_shutdown_callback(lambda: calls.append(True))
    try:
        assert runtime_control.request_shutdown() is True
        assert calls == [True]
    finally:
        runtime_control.register_shutdown_callback(None)
    assert runtime_control.request_shutdown() is False


def test_shutdown_endpoint_requires_configured_token(client, monkeypatch):
    from app.api import lifecycle

    monkeypatch.delenv(lifecycle.SHUTDOWN_ENV, raising=False)
    assert client.post("/api/admin/shutdown").status_code == 404

    monkeypatch.setenv(lifecycle.SHUTDOWN_ENV, "test-shutdown-secret")
    assert client.post("/api/admin/shutdown").status_code == 403

    called = []
    monkeypatch.setattr(lifecycle, "trigger_shutdown", lambda: called.append(True))
    response = client.post(
        "/api/admin/shutdown",
        headers={"X-Shutdown-Token": "test-shutdown-secret"},
    )
    assert response.status_code == 202
    assert response.json()["status"] == "shutting_down"
    assert called == [True]


def test_aborted_new_stream_removes_empty_conversation(client):
    import asyncio

    from app.api.chat import ask_stream
    from app.schemas import AskRequest

    class NoContextPipeline:
        def prepare(self, question, *, conversation_id=None, document_ids=None):
            return PreparedRAG(
                messages=[{"role": "user", "content": question}],
                sources=[],
                model="qwen2.5:1.5b",
                retrieval_query=question,
                no_context=True,
            )

    class FakeRequest:
        async def is_disconnected(self):
            return False

    class SettingsStub:
        def get(self):
            return SimpleNamespace()

    async def open_and_close_stream():
        response = await ask_stream(
            AskRequest(question="Will this conversation survive?"),
            FakeRequest(),
            NoContextPipeline(),
            SettingsStub(),
        )
        iterator = response.body_iterator
        first_chunk = await anext(iterator)
        assert "event: meta" in first_chunk
        await iterator.aclose()

    asyncio.run(open_and_close_stream())
    assert client.get("/api/chat/history").json() == []


def test_chat_stream_events_and_persistence(client):
    class FakeStreamingLLM:
        def stream_generate(self, messages, *, model, settings):
            yield "Hello"
            yield " from the document."

    class StreamingPipeline:
        llm_service = FakeStreamingLLM()

        def prepare(self, question, *, conversation_id=None, document_ids=None):
            return PreparedRAG(
                messages=[{"role": "user", "content": question}],
                sources=[_source()],
                model="qwen2.5:1.5b",
                retrieval_query=question,
                no_context=False,
            )

    _override_pipeline(StreamingPipeline())
    with client.stream(
        "POST", "/api/chat/ask/stream", json={"question": "What is supported?"}
    ) as response:
        body = "".join(response.iter_text())
    assert "event: meta" in body
    assert "event: token" in body
    assert "event: done" in body
    assert "Hello" in body

    history = client.get("/api/chat/history").json()
    assert len(history) == 1
    detail = client.get(f"/api/chat/history/{history[0]['id']}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][1]["content"] == "Hello from the document."


def test_stream_refusal_drops_sources_from_done_and_history(client):
    class RefusingLLM:
        def stream_generate(self, messages, *, model, settings):
            yield "I could not find this information in your uploaded documents."

    class StreamingPipeline:
        llm_service = RefusingLLM()

        def prepare(self, question, *, conversation_id=None, document_ids=None):
            return PreparedRAG(
                messages=[{"role": "user", "content": question}],
                sources=[_source()],
                model="qwen2.5:1.5b",
                retrieval_query=question,
                no_context=False,
            )

    _override_pipeline(StreamingPipeline())
    with client.stream(
        "POST", "/api/chat/ask/stream", json={"question": "Unrelated question?"}
    ) as response:
        body = "".join(response.iter_text())

    done = next(
        block.split("data: ", 1)[1]
        for block in body.split("\n\n")
        if block.startswith("event: done")
    )
    payload = json.loads(done)
    assert payload["answer"] == NO_CONTEXT_ANSWER
    assert payload["sources"] == []
    assert payload["assistant_message"]["sources"] == []

    history = client.get("/api/chat/history").json()
    detail = client.get(f"/api/chat/history/{history[0]['id']}").json()
    assert detail["messages"][1]["content"] == NO_CONTEXT_ANSWER
    assert detail["messages"][1]["sources"] == []


class FakeManager:
    def __init__(self):
        self.pulled: set[str] = set()

    def is_installed(self):
        return True

    def is_server_running(self):
        return True

    def server_latency_ms(self):
        return 2

    def model_status(self, model):
        return {
            "ollama_installed": True,
            "server_running": True,
            "model": model,
            "model_installed": self.has_model(model),
            "installed_models": list(self.pulled),
        }

    def list_models(self):
        return [SimpleNamespace(name=name) for name in self.pulled]

    def has_model(self, model):
        return model in self.pulled or model == "qwen2.5:1.5b"

    def pull_model(self, model):
        yield {"status": "pulling manifest"}
        self.pulled.add(model)
        yield {"status": "success"}

    def verify_generation(self, model):
        return {"ok": True, "model": model, "latency_ms": 2}


def test_health_and_models_endpoints(client):
    manager = FakeManager()
    manager.pulled = {"qwen2.5:1.5b", "nomic-embed-text"}
    app.dependency_overrides[get_model_manager] = lambda: manager

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["components"]["database"]["status"] == "ok"

    models = client.get("/api/health/models")
    assert models.status_code == 200
    assert models.json()["generation"]["installed"] is True
    assert models.json()["embedding"]["installed"] is True

    database = client.get("/api/health/database")
    assert database.status_code == 200
    assert "sqlite" in database.json()


def test_setup_status_pull_and_skip(client):
    manager = FakeManager()
    manager.pulled = {"qwen2.5:1.5b"}  # embedding intentionally missing
    app.dependency_overrides[get_model_manager] = lambda: manager

    status_response = client.get("/api/setup/status")
    assert status_response.status_code == 200
    status = status_response.json()
    assert len(status["steps"]) == 8
    assert status["setup_completed"] is False
    assert status["models"]["embedding"]["installed"] is False

    pull = client.post("/api/setup/pull-models", json={"models": ["nomic-embed-text"]})
    assert pull.status_code == 200
    assert "event: model_done" in pull.text
    assert "event: complete" in pull.text

    skipped = client.post("/api/setup/skip")
    assert skipped.status_code == 200
    assert skipped.json()["setup_completed"] is True
    assert client.get("/api/setup/status").json()["setup_skipped"] is True
