from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.services.chunker import Chunk
from app.services.embedding_service import normalize_vector
from app.services.vector_store import (
    EmbeddingIndexMismatchError,
    VectorStore,
)


def _chunk(doc_id: str, name: str, index: int, text: str, page: int = 1) -> Chunk:
    return Chunk(
        chunk_id=f"{doc_id}:{index}",
        document_id=doc_id,
        document_name=name,
        file_type="txt",
        page_number=page,
        chunk_text=text,
        token_count=len(text.split()),
        index=index,
    )


def _document(doc_id: str, name: str) -> dict:
    return {
        "id": doc_id,
        "filename": name,
        "file_type": "txt",
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
    }


def _vectors(*values):
    return [normalize_vector(list(value)) for value in values]


def test_insert_query_filter_and_delete(tmp_path):
    store = VectorStore(str(tmp_path / "chroma"))
    doc_a = _document("doc-a", "alpha.txt")
    doc_b = _document("doc-b", "beta.txt")
    chunks_a = [
        _chunk("doc-a", "alpha.txt", 0, "Cats are small domesticated animals."),
        _chunk("doc-a", "alpha.txt", 1, "Dogs are loyal companion animals."),
    ]
    chunks_b = [
        _chunk("doc-b", "beta.txt", 0, "Vector databases store embeddings."),
    ]
    store.replace_document_chunks(
        doc_a, chunks_a, _vectors([1, 0, 0, 0], [0.9, 0.1, 0, 0]),
        embedding_model="nomic-embed-text",
    )
    store.replace_document_chunks(
        doc_b, chunks_b, _vectors([0, 1, 0, 0]),
        embedding_model="nomic-embed-text",
    )
    assert store.count() == 3

    matches = store.query(
        _vectors([1, 0, 0, 0])[0],
        top_k=5,
        document_ids=None,
        embedding_model="nomic-embed-text",
    )
    assert matches
    assert matches[0].document_name == "alpha.txt"
    assert matches[0].similarity > 0.9

    filtered = store.query(
        _vectors([1, 0, 0, 0])[0],
        top_k=5,
        document_ids=["doc-b"],
        embedding_model="nomic-embed-text",
    )
    assert len(filtered) == 1
    assert filtered[0].document_id == "doc-b"

    store.delete_document("doc-b")
    assert store.count() == 2
    remaining = store.query(
        _vectors([1, 0, 0, 0])[0],
        top_k=5,
        document_ids=None,
        embedding_model="nomic-embed-text",
    )
    assert all(match.document_id == "doc-a" for match in remaining)


def test_persists_across_instances(tmp_path):
    path = str(tmp_path / "chroma")
    first = VectorStore(path)
    first.replace_document_chunks(
        _document("doc-a", "alpha.txt"),
        [_chunk("doc-a", "alpha.txt", 0, "Persistent vector content.")],
        _vectors([1, 2, 3, 4]),
        embedding_model="nomic-embed-text",
    )
    assert first.count() == 1

    reopened = VectorStore(path)
    assert reopened.count() == 1
    info = reopened.get_index_info()
    assert info["embedding_model"] == "nomic-embed-text"
    assert info["dimension"] == 4


def test_embedding_model_mismatch_requires_reindex(tmp_path):
    store = VectorStore(str(tmp_path / "chroma"))
    store.replace_document_chunks(
        _document("doc-a", "alpha.txt"),
        [_chunk("doc-a", "alpha.txt", 0, "Indexed content.")],
        _vectors([1, 0, 0, 0]),
        embedding_model="nomic-embed-text",
    )
    with pytest.raises(EmbeddingIndexMismatchError, match="Re-index"):
        store.query(
            _vectors([1, 0, 0, 0])[0],
            top_k=4,
            document_ids=None,
            embedding_model="different-embed",
        )


def test_upsert_avoids_duplicate_chunk_ids(tmp_path):
    store = VectorStore(str(tmp_path / "chroma"))
    doc = _document("doc-a", "alpha.txt")
    chunk = _chunk("doc-a", "alpha.txt", 0, "Same chunk.")
    store.replace_document_chunks(
        doc, [chunk], _vectors([1, 0, 0]), embedding_model="nomic-embed-text"
    )
    store.replace_document_chunks(
        doc, [chunk], _vectors([1, 0, 0]), embedding_model="nomic-embed-text"
    )
    assert store.count() == 1
