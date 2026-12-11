"""Conversation REST API and grounded, optional-streaming chat."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool

from app.database import models as db_models
from app.deps import get_rag_pipeline, get_settings_service
from app.rag.pipeline import NO_CONTEXT_ANSWER, PreparedRAG, RAGPipeline
from app.schemas import (
    AskRequest,
    ChatAnswerResponse,
    ConversationDetail,
    ConversationOut,
    MessageOut,
    MessageResponse,
    RenameConversationRequest,
)
from app.services.embedding_service import EmbeddingError
from app.services.llm_service import LLMError
from app.services.settings_service import SettingsService
from app.services.vector_store import VectorStoreError
from app.utils.logger import get_logger
from app.utils.validators import ValidationError, validate_document_id

logger = get_logger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])


def _conversation_or_404(conversation_id: str) -> dict[str, Any]:
    conversation = db_models.get_conversation(conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conversation


def _validate_selected_documents(document_ids: list[str]) -> list[str]:
    cleaned: list[str] = []
    for document_id in dict.fromkeys(document_ids):
        try:
            validate_document_id(document_id)
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail="Invalid document selection.") from exc
        document = db_models.get_document(document_id)
        if not document:
            raise HTTPException(
                status_code=400,
                detail="One of the selected documents no longer exists.",
            )
        if document["status"] != "ready":
            raise HTTPException(
                status_code=400,
                detail=f"'{document['filename']}' is not ready yet. Wait for indexing to finish.",
            )
        cleaned.append(document_id)
    return cleaned


def _resolve_documents(
    conversation: dict[str, Any] | None,
    requested: list[str] | None,
) -> list[str]:
    if requested is not None:
        return _validate_selected_documents(requested)

    stored = db_models.serialize_conversation(conversation)["document_ids"] if conversation else []
    if not stored:
        return []
    # Stale selections (deleted/failed documents) silently fall back to all
    # ready documents rather than breaking conversation history.
    valid: list[str] = []
    for document_id in stored:
        document = db_models.get_document(document_id)
        if document and document["status"] == "ready":
            valid.append(document_id)
    return valid


def _prepare_conversation(
    payload: AskRequest,
) -> tuple[dict[str, Any], bool, list[str]]:
    created = False
    conversation: dict[str, Any] | None = None
    if payload.conversation_id:
        conversation = _conversation_or_404(payload.conversation_id)
        selected = _resolve_documents(conversation, payload.document_ids)
        db_models.update_conversation_documents(conversation["id"], selected)
    else:
        selected = _resolve_documents(None, payload.document_ids)
        title = " ".join(payload.question.split())[:80]
        conversation = db_models.create_conversation(title, selected)
        created = True
    return conversation, created, selected


def _prepare_chat(
    payload: AskRequest, pipeline: RAGPipeline
) -> tuple[dict[str, Any], bool, list[str], PreparedRAG]:
    conversation, created, selected = _prepare_conversation(payload)
    try:
        prepared = pipeline.prepare(
            payload.question,
            conversation_id=conversation["id"],
            document_ids=selected,
        )
    except Exception:
        if created:
            db_models.delete_conversation(conversation["id"])
        raise
    return conversation, created, selected, prepared


def _save_exchange(
    *,
    conversation_id: str,
    question: str,
    answer: str,
    sources: list[dict[str, Any]],
    model: str,
    latency_ms: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    user_message = db_models.add_message(
        conversation_id, "user", question
    )
    assistant_message = db_models.add_message(
        conversation_id,
        "assistant",
        answer,
        sources=sources,
        model=model,
        latency_ms=latency_ms,
    )
    return user_message, assistant_message


def _raise_mapped_error(exc: Exception) -> None:
    if isinstance(exc, HTTPException):
        raise exc
    if isinstance(exc, LLMError):
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if isinstance(exc, EmbeddingError):
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if isinstance(exc, VectorStoreError):
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/ask", response_model=ChatAnswerResponse)
def ask(
    payload: AskRequest,
    pipeline: RAGPipeline = Depends(get_rag_pipeline),
) -> ChatAnswerResponse:
    conversation, created, selected = _prepare_conversation(payload)
    try:
        result = pipeline.answer(
            payload.question,
            conversation_id=conversation["id"],
            document_ids=selected,
        )
    except Exception as exc:
        if created:
            db_models.delete_conversation(conversation["id"])
        _raise_mapped_error(exc)
        logger.exception("Chat request failed")
        raise HTTPException(
            status_code=500,
            detail="The question could not be answered. Please retry.",
        ) from exc

    sources = [source.to_dict() for source in result.sources]
    user_message, assistant_message = _save_exchange(
        conversation_id=conversation["id"],
        question=payload.question,
        answer=result.answer,
        sources=sources,
        model=result.model,
        latency_ms=result.latency_ms,
    )
    return ChatAnswerResponse(
        conversation_id=conversation["id"],
        user_message=MessageOut(**user_message),
        assistant_message=MessageOut(**assistant_message),
        model=result.model,
        latency_ms=result.latency_ms,
    )


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/ask/stream", summary="Ask a question with token streaming (SSE)")
async def ask_stream(
    payload: AskRequest,
    request: Request,
    pipeline: RAGPipeline = Depends(get_rag_pipeline),
    settings_service: SettingsService = Depends(get_settings_service),
) -> StreamingResponse:
    try:
        conversation, created, selected, prepared = await run_in_threadpool(
            _prepare_chat, payload, pipeline
        )
    except Exception as exc:
        _raise_mapped_error(exc)
        logger.exception("Streaming chat preparation failed")
        raise HTTPException(
            status_code=500, detail="The question could not be prepared. Please retry."
        ) from exc

    settings = await run_in_threadpool(settings_service.get)
    started = time.perf_counter()

    async def generator() -> AsyncIterator[str]:
        source_payload = [source.to_dict() for source in prepared.sources]
        saved_exchange = False
        try:
            yield _sse(
                "meta",
                {
                    "conversation_id": conversation["id"],
                    "model": prepared.model,
                    "sources": source_payload,
                    "no_context": prepared.no_context,
                },
            )

            parts: list[str] = []
            if prepared.no_context:
                parts.append(NO_CONTEXT_ANSWER)
                yield _sse("token", {"token": NO_CONTEXT_ANSWER})
            else:
                from app.services.llm_service import LLMService

                # Use the configured LLM through the pipeline's service.
                llm: LLMService = pipeline.llm_service
                iterator = llm.stream_generate(
                    prepared.messages, model=prepared.model, settings=settings
                )
                async for piece in iterate_in_threadpool(iterator):
                    if await request.is_disconnected():
                        logger.info("Client disconnected from streaming answer")
                        return
                    parts.append(piece)
                    yield _sse("token", {"token": piece})

            full_answer = "".join(parts).strip()
            from app.rag.pipeline import is_no_context_answer
            from app.rag.prompts import clean_generated_answer

            cleaned = clean_generated_answer(full_answer)
            if not cleaned:
                raise LLMError("The model returned an empty answer. Please retry.")

            # The model may refuse even when weak retrieval matches exist. The
            # `done` event and stored message must not advertise those chunks.
            final_sources = [] if is_no_context_answer(cleaned) else source_payload

            latency_ms = int((time.perf_counter() - started) * 1000)
            user_message, assistant_message = await run_in_threadpool(
                _save_exchange,
                conversation_id=conversation["id"],
                question=payload.question,
                answer=cleaned,
                sources=final_sources,
                model=prepared.model,
                latency_ms=latency_ms,
            )
            saved_exchange = True
            yield _sse(
                "done",
                {
                    "conversation_id": conversation["id"],
                    "user_message": MessageOut(**user_message).model_dump(),
                    "assistant_message": MessageOut(**assistant_message).model_dump(),
                    "answer": cleaned,
                    "sources": final_sources,
                    "model": prepared.model,
                    "latency_ms": latency_ms,
                },
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - surface a safe SSE error
            logger.exception("Streaming generation failed")
            message = str(exc) if isinstance(exc, (LLMError, EmbeddingError)) else (
                "The answer could not be generated. Please retry."
            )
            yield _sse("error", {"message": message})
        finally:
            # A brand-new conversation only exists so the stream has a stable
            # identity. If the client stops before an exchange is saved, remove
            # it instead of leaving an empty row in history.
            if created and not saved_exchange:
                try:
                    db_models.delete_conversation(conversation["id"])
                except Exception:
                    logger.warning(
                        "Could not clean up an aborted empty conversation",
                        exc_info=True,
                    )

    headers = {
        "Cache-Control": "no-cache, no-transform",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    }
    return StreamingResponse(
        generator(), media_type="text/event-stream", headers=headers
    )


@router.get("/history", response_model=list[ConversationOut])
def list_history() -> list[ConversationOut]:
    return [
        ConversationOut(**db_models.serialize_conversation(item))
        for item in db_models.list_conversations()
    ]


@router.get("/history/{conversation_id}", response_model=ConversationDetail)
def get_history(conversation_id: str) -> ConversationDetail:
    conversation = _conversation_or_404(conversation_id)
    messages = db_models.list_messages(conversation_id)
    serialized = db_models.serialize_conversation(conversation)
    serialized["message_count"] = len(messages)
    if messages:
        serialized["last_message"] = messages[-1]["content"]
    return ConversationDetail(
        conversation=ConversationOut(**serialized),
        messages=[MessageOut(**message) for message in messages],
    )


@router.patch("/history/{conversation_id}", response_model=ConversationOut)
def rename_history(
    conversation_id: str, payload: RenameConversationRequest
) -> ConversationOut:
    _conversation_or_404(conversation_id)
    updated = db_models.rename_conversation(conversation_id, payload.title)
    if not updated:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return ConversationOut(**db_models.serialize_conversation(updated))


@router.delete("/history/{conversation_id}", response_model=MessageResponse)
def delete_history(conversation_id: str) -> MessageResponse:
    _conversation_or_404(conversation_id)
    db_models.delete_conversation(conversation_id)
    return MessageResponse(message="Conversation deleted.")
