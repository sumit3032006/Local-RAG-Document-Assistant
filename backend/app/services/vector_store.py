"""Persistent ChromaDB vector storage for document chunks."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Sequence

# Local telemetry must stay off for a private desktop application.
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("CHROMA_TELEMETRY_ENABLED", "False")

import chromadb  # noqa: E402
from chromadb.config import Settings as ChromaSettings  # noqa: E402

from app.config import get_config  # noqa: E402
from app.services.chunker import Chunk  # noqa: E402
from app.utils.logger import get_logger  # noqa: E402

logger = get_logger(__name__)

COLLECTION_NAME = "document_chunks"


class VectorStoreError(Exception):
    pass


class EmbeddingIndexMismatchError(VectorStoreError):
    def __init__(self, indexed_model: str, configured_model: str):
        self.indexed_model = indexed_model
        self.configured_model = configured_model
        super().__init__(
            f"The vector index was built with embedding model '{indexed_model}', "
            f"but settings use '{configured_model}'. Re-index your documents."
        )


@dataclass
class VectorMatch:
    chunk_id: str
    document_id: str
    document_name: str
    file_type: str
    page_number: int | None
    chunk_text: str
    distance: float
    similarity: float
    metadata: dict[str, Any]


class VectorStore:
    def __init__(self, persist_path: str | None = None):
        config = get_config()
        self.path = persist_path or str(config.chroma_dir)
        config.ensure_directories()
        try:
            self.client = chromadb.PersistentClient(
                path=self.path,
                settings=ChromaSettings(anonymized_telemetry=False),
            )
        except Exception as exc:
            raise VectorStoreError(
                "The vector database could not be opened. Check that the data folder "
                "is writable, then restart the application."
            ) from exc

    # ------------------------------------------------------------- internal
    def _collection(self, create: bool = False):
        try:
            return self.client.get_collection(COLLECTION_NAME)
        except Exception:
            if not create:
                return None
            try:
                return self.client.create_collection(
                    name=COLLECTION_NAME,
                    metadata={
                        "hnsw:space": "cosine",
                        "embedding_model": "",
                        "dimension": 0,
                        "normalized": True,
                    },
                )
            except Exception as exc:
                raise VectorStoreError(
                    "The vector collection could not be created. "
                    "Check disk space and data folder permissions."
                ) from exc

    def count(self) -> int:
        collection = self._collection(create=False)
        if collection is None:
            return 0
        try:
            return int(collection.count())
        except Exception as exc:
            raise VectorStoreError("Could not read the vector database.") from exc

    def get_index_info(self) -> dict[str, Any]:
        collection = self._collection(create=False)
        if collection is None:
            return {
                "exists": False,
                "count": 0,
                "embedding_model": None,
                "dimension": None,
                "distance": "cosine",
            }
        metadata = dict(collection.metadata or {})
        try:
            count = collection.count()
        except Exception:
            count = 0
        return {
            "exists": True,
            "count": count,
            "embedding_model": metadata.get("embedding_model") or None,
            "dimension": metadata.get("dimension") or None,
            "distance": metadata.get("hnsw:space", "cosine"),
        }

    def ensure_index(self, embedding_model: str, dimension: int) -> dict[str, Any]:
        """Create/verify the collection and its embedding identity."""
        collection = self._collection(create=True)
        assert collection is not None
        metadata = dict(collection.metadata or {})
        indexed_model = metadata.get("embedding_model")
        indexed_dimension = int(metadata.get("dimension") or 0)

        if collection.count() > 0:
            if indexed_model and indexed_model != embedding_model:
                raise EmbeddingIndexMismatchError(indexed_model, embedding_model)
            if indexed_dimension and indexed_dimension != dimension:
                raise VectorStoreError(
                    f"Embedding dimension changed from {indexed_dimension} to {dimension}. "
                    "Re-index all documents."
                )

        # Chroma rejects attempts to set `hnsw:space` on modify even when the
        # value is unchanged. Distance is fixed at collection creation; only
        # the embedding identity needs persisting.
        identity = {
            "embedding_model": embedding_model,
            "dimension": dimension,
            "normalized": True,
        }
        if any(metadata.get(key) != value for key, value in identity.items()):
            try:
                collection.modify(metadata=identity)
            except Exception:
                # Best-effort on older Chroma versions; normalized vectors and
                # the fixed cosine space still guarantee correct search.
                logger.warning("Could not persist embedding identity in Chroma", exc_info=True)
        updated_metadata = dict(collection.metadata or {})
        return {
            "exists": True,
            "count": collection.count(),
            "embedding_model": embedding_model,
            "dimension": dimension,
            "distance": updated_metadata.get("hnsw:space", "cosine"),
        }

    def _require_collection(self, embedding_model: str):
        collection = self._collection(create=False)
        if collection is None:
            return None
        metadata = dict(collection.metadata or {})
        indexed_model = metadata.get("embedding_model")
        if collection.count() > 0 and indexed_model and indexed_model != embedding_model:
            raise EmbeddingIndexMismatchError(indexed_model, embedding_model)
        return collection

    # ------------------------------------------------------------- mutation
    def replace_document_chunks(
        self,
        document: dict[str, Any],
        chunks: Sequence[Chunk],
        embeddings: Sequence[list[float]],
        *,
        embedding_model: str,
        batch_size: int = 100,
    ) -> int:
        if len(chunks) != len(embeddings):
            raise VectorStoreError("Chunk and embedding counts do not match.")
        if not chunks:
            return 0

        dimension = len(embeddings[0])
        self.ensure_index(embedding_model, dimension)
        collection = self._require_collection(embedding_model)
        if collection is None:
            raise VectorStoreError("The vector collection is unavailable.")

        # Re-indexing replaces the document atomically from the user's view.
        self.delete_document(document["id"], missing_ok=True)

        inserted = 0
        for offset in range(0, len(chunks), batch_size):
            batch_chunks = chunks[offset : offset + batch_size]
            batch_vectors = embeddings[offset : offset + batch_size]
            ids = [chunk.chunk_id for chunk in batch_chunks]
            metadatas = [
                {
                    "document_id": document["id"],
                    "document_name": document["filename"],
                    "file_type": document["file_type"],
                    "page_number": int(chunk.page_number or 0),
                    "chunk_index": int(chunk.index),
                    "token_count": int(chunk.token_count),
                    "uploaded_at": document["uploaded_at"],
                    "embedding_model": embedding_model,
                }
                for chunk in batch_chunks
            ]
            try:
                collection.upsert(
                    ids=ids,
                    embeddings=batch_vectors,
                    documents=[chunk.chunk_text for chunk in batch_chunks],
                    metadatas=metadatas,
                )
            except Exception as exc:
                raise VectorStoreError(
                    "Could not write chunks to the vector database. "
                    "Check available disk space, then retry indexing."
                ) from exc
            inserted += len(ids)

        logger.info(
            "Indexed %s chunks for %s", inserted, document.get("filename", document["id"])
        )
        return inserted

    def delete_document(self, document_id: str, missing_ok: bool = True) -> None:
        collection = self._collection(create=False)
        if collection is None:
            if missing_ok:
                return
            raise VectorStoreError("The vector collection does not exist.")
        try:
            collection.delete(where={"document_id": document_id})
        except Exception as exc:
            if missing_ok:
                logger.warning("Vector deletion failed for %s", document_id, exc_info=True)
                return
            raise VectorStoreError("Could not delete vectors for this document.") from exc

    # --------------------------------------------------------------- search
    def query(
        self,
        embedding: list[float],
        *,
        top_k: int,
        document_ids: list[str] | None,
        embedding_model: str,
    ) -> list[VectorMatch]:
        collection = self._require_collection(embedding_model)
        if collection is None or collection.count() == 0:
            return []

        where: dict[str, Any] | None = None
        if document_ids:
            if len(document_ids) == 1:
                where = {"document_id": document_ids[0]}
            else:
                where = {"document_id": {"$in": list(document_ids)}}

        try:
            result = collection.query(
                query_embeddings=[embedding],
                n_results=max(1, top_k),
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:
            message = str(exc).lower()
            if "no" in message and ("index" in message or "record" in message):
                return []
            logger.exception("Vector query failed")
            raise VectorStoreError(
                "Semantic search failed. The vector database may need to be rebuilt."
            ) from exc

        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]

        matches: list[VectorMatch] = []
        for chunk_id, text, metadata, distance in zip(
            ids, documents, metadatas, distances
        ):
            meta = dict(metadata or {})
            distance_value = float(distance)
            similarity = max(-1.0, min(1.0, 1.0 - distance_value))
            page = meta.get("page_number")
            matches.append(
                VectorMatch(
                    chunk_id=str(chunk_id),
                    document_id=str(meta.get("document_id", "")),
                    document_name=str(meta.get("document_name", "Unknown document")),
                    file_type=str(meta.get("file_type", "document")),
                    page_number=int(page) if page else None,
                    chunk_text=text or "",
                    distance=distance_value,
                    similarity=similarity,
                    metadata=meta,
                )
            )
        return matches

    def reset_collection(self) -> None:
        """Destructive helper used only by explicit re-index/reset actions."""
        try:
            self.client.delete_collection(COLLECTION_NAME)
        except Exception:
            logger.info("No vector collection existed to reset")
