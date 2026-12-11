"""Pydantic API schemas and runtime settings validation."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.config import get_config

DocumentStatus = Literal[
    "uploaded", "extracting", "chunking", "embedding", "indexing", "ready", "failed"
]
Theme = Literal["dark", "light"]

ALLOWED_GENERATION_MODELS = ("qwen2.5:1.5b", "qwen2.5:0.5b")
SUPPORTED_EXTENSIONS = (".pdf", ".docx", ".txt", ".md")


class RuntimeSettings(BaseModel):
    """User-adjustable RAG settings persisted in SQLite."""

    model_config = ConfigDict(protected_namespaces=())

    generation_model: str = Field(default_factory=lambda: get_config().generation_model)
    embedding_model: str = Field(default_factory=lambda: get_config().embedding_model)
    temperature: float = Field(default=0.2, ge=0.0, le=1.5)
    chunk_size: int = Field(default=500, ge=100, le=2000)
    chunk_overlap: int = Field(default=80, ge=0, le=500)
    top_k: int = Field(default=4, ge=1, le=12)
    relevance_threshold: float = Field(default=0.25, ge=-1.0, le=1.0)
    num_ctx: int = Field(default=4096, ge=1024, le=8192)
    num_predict: int = Field(default=512, ge=64, le=2048)
    theme: Theme = "dark"

    @field_validator("generation_model")
    @classmethod
    def _validate_generation_model(cls, value: str) -> str:
        if value not in ALLOWED_GENERATION_MODELS:
            raise ValueError(
                "generation_model must be one of: " + ", ".join(ALLOWED_GENERATION_MODELS)
            )
        return value

    @field_validator("embedding_model")
    @classmethod
    def _validate_embedding_model(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 120:
            raise ValueError("embedding_model must be a non-empty model name")
        return value

    @model_validator(mode="after")
    def _overlap_must_fit(self) -> "RuntimeSettings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generation_model: str | None = None
    embedding_model: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=1.5)
    chunk_size: int | None = Field(default=None, ge=100, le=2000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=500)
    top_k: int | None = Field(default=None, ge=1, le=12)
    relevance_threshold: float | None = Field(default=None, ge=-1.0, le=1.0)
    num_ctx: int | None = Field(default=None, ge=1024, le=8192)
    num_predict: int | None = Field(default=None, ge=64, le=2048)
    theme: Theme | None = None


class SourceOut(BaseModel):
    index: int
    chunk_id: str
    document_id: str
    document_name: str
    file_type: str
    page_number: int | None = None
    excerpt: str
    similarity: float


class DocumentOut(BaseModel):
    id: str
    filename: str
    file_type: str
    size_bytes: int
    page_count: int | None = None
    status: DocumentStatus
    progress: int = 0
    error: str | None = None
    warnings: list[str] = Field(default_factory=list)
    chunk_count: int = 0
    uploaded_at: str
    processed_at: str | None = None


class UploadResponse(BaseModel):
    document: DocumentOut
    message: str


class DocumentListResponse(BaseModel):
    documents: list[DocumentOut]
    total: int


class ConversationOut(BaseModel):
    id: str
    title: str
    document_ids: list[str] = Field(default_factory=list)
    created_at: str
    updated_at: str
    message_count: int = 0
    last_message: str | None = None


class MessageOut(BaseModel):
    id: str
    conversation_id: str
    role: Literal["user", "assistant"]
    content: str
    sources: list[SourceOut] = Field(default_factory=list)
    model: str | None = None
    latency_ms: int | None = None
    created_at: str


class ConversationDetail(BaseModel):
    conversation: ConversationOut
    messages: list[MessageOut]


class RenameConversationRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("title cannot be blank")
        return cleaned


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, max_length=64)
    document_ids: list[str] | None = Field(default=None, max_length=100)

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("question cannot be blank")
        return cleaned


class ChatAnswerResponse(BaseModel):
    conversation_id: str
    user_message: MessageOut
    assistant_message: MessageOut
    model: str
    latency_ms: int | None = None


class SettingsResponse(BaseModel):
    settings: RuntimeSettings
    options: dict[str, Any]
    embedding_index: dict[str, Any]
    reindex_required: bool = False


class HealthComponent(BaseModel):
    status: Literal["ok", "error", "warning", "unknown"]
    message: str | None = None
    latency_ms: int | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded", "error"]
    app: str
    version: str
    uptime_seconds: float
    components: dict[str, HealthComponent]


class MessageResponse(BaseModel):
    message: str


class ReindexResponse(BaseModel):
    document: DocumentOut
    message: str
