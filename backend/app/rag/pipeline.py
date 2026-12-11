"""End-to-end RAG orchestration."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any

from app.database import models as db_models
from app.rag.prompts import (
    NO_CONTEXT_ANSWER,
    build_messages,
    clean_generated_answer,
)
from app.services.llm_service import GenerationError, LLMService
from app.services.retriever import RetrievalResult, Retriever
from app.services.settings_service import SettingsService
from app.utils.logger import get_logger

logger = get_logger(__name__)

_FOLLOW_UP_START = re.compile(
    r"^(it|its|they|them|their|this|that|these|those|he|she|there|and|also|"
    r"what about|how about|why|how|can you explain|tell me more)\b",
    re.IGNORECASE,
)


@dataclass
class RAGSource:
    index: int
    chunk_id: str
    document_id: str
    document_name: str
    file_type: str
    page_number: int | None
    excerpt: str
    similarity: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "document_name": self.document_name,
            "file_type": self.file_type,
            "page_number": self.page_number,
            "excerpt": self.excerpt,
            "similarity": round(self.similarity, 4),
        }


@dataclass
class RAGAnswer:
    answer: str
    sources: list[RAGSource] = field(default_factory=list)
    model: str = ""
    retrieval_query: str = ""
    no_context: bool = False
    latency_ms: int = 0


@dataclass
class PreparedRAG:
    messages: list[dict[str, str]]
    sources: list[RAGSource]
    model: str
    retrieval_query: str
    no_context: bool


def _excerpt(text: str, limit: int = 700) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1].rstrip() + "…"


def is_no_context_answer(answer: str) -> bool:
    """True when the model returned the exact refusal sentence.

    Retrieval can be above the similarity threshold for an unrelated question.
    If the model still refuses, exposing those chunks as citations would imply
    support that does not exist. The caller must discard them.
    """
    return answer.strip().casefold() == NO_CONTEXT_ANSWER.casefold()


def build_sources(results: list[RetrievalResult]) -> list[RAGSource]:
    """Create citations only from actually retrieved chunks."""
    return [
        RAGSource(
            index=index,
            chunk_id=result.chunk_id,
            document_id=result.document_id,
            document_name=result.document_name,
            file_type=result.file_type,
            page_number=result.page_number,
            excerpt=_excerpt(result.chunk_text),
            similarity=result.similarity,
        )
        for index, result in enumerate(results, start=1)
    ]


class RAGPipeline:
    def __init__(
        self,
        retriever: Retriever,
        llm_service: LLMService,
        settings_service: SettingsService,
    ):
        self.retriever = retriever
        self.llm_service = llm_service
        self.settings_service = settings_service

    def _follow_up_question(self, question: str, conversation_id: str | None) -> str | None:
        if not conversation_id:
            return None
        try:
            recent = db_models.recent_user_messages(conversation_id, limit=4)
        except Exception:
            logger.warning("Could not load conversation context", exc_info=True)
            return None
        current = " ".join(question.lower().split())
        previous = [
            item for item in recent if " ".join(item.lower().split()) != current
        ]
        if not previous:
            return None
        is_short = len(re.findall(r"\w+", question)) <= 7
        if is_short or _FOLLOW_UP_START.match(question.strip()):
            return previous[0]
        return None

    def prepare(
        self,
        question: str,
        *,
        conversation_id: str | None = None,
        document_ids: list[str] | None = None,
    ) -> PreparedRAG:
        settings = self.settings_service.get()
        previous_question = self._follow_up_question(question, conversation_id)
        retrieval_query = (
            f"{previous_question}\n{question}" if previous_question else question
        )

        results = self.retriever.retrieve(
            retrieval_query,
            top_k=settings.top_k,
            relevance_threshold=settings.relevance_threshold,
            document_ids=document_ids,
        )
        sources = build_sources(results)
        messages = build_messages(
            question,
            results,
            previous_question=previous_question,
        )
        return PreparedRAG(
            messages=messages,
            sources=sources,
            model=settings.generation_model,
            retrieval_query=retrieval_query,
            no_context=not results,
        )

    def answer(
        self,
        question: str,
        *,
        conversation_id: str | None = None,
        document_ids: list[str] | None = None,
    ) -> RAGAnswer:
        started = time.perf_counter()
        settings = self.settings_service.get()
        prepared = self.prepare(
            question,
            conversation_id=conversation_id,
            document_ids=document_ids,
        )

        if prepared.no_context:
            return RAGAnswer(
                answer=NO_CONTEXT_ANSWER,
                sources=[],
                model=prepared.model,
                retrieval_query=prepared.retrieval_query,
                no_context=True,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

        generated = self.llm_service.generate(
            prepared.messages,
            model=prepared.model,
            settings=settings,
        )
        cleaned = clean_generated_answer(generated)
        if not cleaned:
            raise GenerationError("The model returned an empty answer. Please retry.")

        no_context = is_no_context_answer(cleaned)
        return RAGAnswer(
            answer=cleaned,
            # A refusal must not carry citations from weak, unrelated matches.
            sources=[] if no_context else prepared.sources,
            model=prepared.model,
            retrieval_query=prepared.retrieval_query,
            no_context=no_context,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
