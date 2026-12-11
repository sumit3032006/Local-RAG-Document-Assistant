"""FastAPI dependency factories.

Keeping construction here makes unit tests able to override providers without a
running Ollama server or a real Chroma database.
"""

from __future__ import annotations

from functools import lru_cache

from app.rag.pipeline import RAGPipeline
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService
from app.services.model_manager import ModelManager
from app.services.retriever import Retriever
from app.services.settings_service import SettingsService
from app.services.vector_store import VectorStore


@lru_cache(maxsize=1)
def get_settings_service() -> SettingsService:
    return SettingsService()


@lru_cache(maxsize=1)
def get_vector_store() -> VectorStore:
    return VectorStore()


@lru_cache(maxsize=1)
def get_model_manager() -> ModelManager:
    return ModelManager()


@lru_cache(maxsize=1)
def get_llm_service() -> LLMService:
    return LLMService()


def get_embedding_service() -> EmbeddingService:
    # Not cached: changing the embedding model in settings must take effect.
    model = get_settings_service().get().embedding_model
    return EmbeddingService(model=model)


def get_retriever() -> Retriever:
    return Retriever(
        get_embedding_service(),
        get_vector_store(),
        get_settings_service(),
    )


def get_rag_pipeline() -> RAGPipeline:
    return RAGPipeline(
        get_retriever(),
        get_llm_service(),
        get_settings_service(),
    )


def clear_dependency_caches() -> None:
    get_settings_service.cache_clear()
    get_vector_store.cache_clear()
    get_model_manager.cache_clear()
    get_llm_service.cache_clear()
