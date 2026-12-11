"""Semantic retrieval with relevance filtering and document selection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.embedding_service import EmbeddingService
from app.services.settings_service import SettingsService
from app.services.vector_store import VectorMatch, VectorStore
from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class RetrievalResult:
    chunk_id: str
    document_id: str
    document_name: str
    file_type: str
    page_number: int | None
    chunk_text: str
    similarity: float
    metadata: dict[str, Any]

    @property
    def source_key(self) -> tuple[str, int | None]:
        return (self.document_id, self.page_number)


class Retriever:
    def __init__(
        self,
        embedding_service: EmbeddingService,
        vector_store: VectorStore,
        settings_service: SettingsService,
    ):
        self.embedding_service = embedding_service
        self.vector_store = vector_store
        self.settings_service = settings_service

    def retrieve(
        self,
        question: str,
        *,
        top_k: int | None = None,
        relevance_threshold: float | None = None,
        document_ids: list[str] | None = None,
    ) -> list[RetrievalResult]:
        settings = self.settings_service.get()
        k = top_k if top_k is not None else settings.top_k
        threshold = (
            relevance_threshold
            if relevance_threshold is not None
            else settings.relevance_threshold
        )
        selected = [doc for doc in (document_ids or []) if doc]

        query_embedding = self.embedding_service.embed_query(question)
        raw_matches: list[VectorMatch] = self.vector_store.query(
            query_embedding,
            top_k=k,
            document_ids=selected or None,
            embedding_model=settings.embedding_model,
        )

        filtered = [
            RetrievalResult(
                chunk_id=match.chunk_id,
                document_id=match.document_id,
                document_name=match.document_name,
                file_type=match.file_type,
                page_number=match.page_number,
                chunk_text=match.chunk_text,
                similarity=match.similarity,
                metadata=match.metadata,
            )
            for match in raw_matches
            if match.similarity >= threshold and match.chunk_text.strip()
        ]

        logger.info(
            "Retrieved %s/%s chunks above threshold %.2f (top_k=%s, docs=%s)",
            len(filtered),
            len(raw_matches),
            threshold,
            k,
            len(selected) if selected else "all",
        )
        return filtered[:k]
