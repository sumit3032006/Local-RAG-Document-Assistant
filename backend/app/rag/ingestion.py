"""Secure upload storage and the document ingestion pipeline."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import quote

from app.config import get_config
from app.database import models as db_models
from app.rag.prompts import NO_CONTEXT_ANSWER  # noqa: F401  (public re-export)
from app.services.chunker import Chunk, chunk_document
from app.services.document_loader import (
    DocumentExtractionError,
    EmptyDocumentError,
    ExtractedDocument,
    load_document,
)
from app.services.embedding_service import EmbeddingError, EmbeddingService
from app.services.settings_service import SettingsService
from app.services.text_cleaner import clean_document
from app.services.vector_store import VectorStore, VectorStoreError
from app.utils.logger import get_logger
from app.utils.validators import (
    ValidationError,
    require_within_directory,
    sanitize_filename,
    stored_filename_for,
    validate_document_id,
    validate_extension,
    validate_size,
)

logger = get_logger(__name__)


class DuplicateDocumentError(Exception):
    def __init__(self, existing: dict[str, Any]):
        self.existing = existing
        super().__init__(
            f"This file was already uploaded as '{existing['filename']}'."
        )


class DocumentNotFoundError(Exception):
    pass


class DocumentProcessingError(Exception):
    pass


class DocumentBusyError(DocumentProcessingError):
    pass


PROCESSING_STATUSES = {"extracting", "chunking", "embedding", "indexing"}


def save_upload(data: bytes, raw_filename: str | None) -> dict[str, Any]:
    """Validate and persist an uploaded file. Returns the document row."""
    config = get_config()
    config.ensure_directories()

    display_name = sanitize_filename(raw_filename)
    extension = validate_extension(display_name)
    validate_size(len(data), config.max_upload_mb)

    digest = hashlib.sha256(data).hexdigest()
    existing = db_models.get_document_by_hash(digest)
    if existing:
        raise DuplicateDocumentError(existing)

    document_id = db_models.new_id()
    stored_name = stored_filename_for(document_id, extension)
    target = require_within_directory(
        config.uploads_dir / stored_name, config.uploads_dir
    )

    # Write to a temporary file first so a crash cannot leave a half upload.
    temp_path = target.with_suffix(".uploading")
    try:
        temp_path.write_bytes(data)
        temp_path.replace(target)
    except OSError as exc:
        temp_path.unlink(missing_ok=True)
        raise DocumentProcessingError(
            "The file could not be saved. Check available disk space and permissions."
        ) from exc

    try:
        document = db_models.create_document(
            filename=display_name,
            stored_filename=stored_name,
            file_type=extension,
            size_bytes=len(data),
            sha256=digest,
            document_id=document_id,
        )
    except sqlite3.IntegrityError as exc:
        target.unlink(missing_ok=True)
        duplicate = db_models.get_document_by_hash(digest)
        if duplicate:
            raise DuplicateDocumentError(duplicate) from exc
        raise
    except Exception:
        target.unlink(missing_ok=True)
        raise

    logger.info("Stored upload %s as %s", display_name, stored_name)
    return document


def _upload_path(document: dict[str, Any]) -> Path:
    config = get_config()
    return require_within_directory(
        config.uploads_dir / document["stored_filename"], config.uploads_dir
    )


def _set_status(
    document_id: str,
    status: str,
    progress: int,
    **extra: Any,
) -> None:
    db_models.update_document(
        document_id,
        status=status,
        progress=max(0, min(100, int(progress))),
        **extra,
    )


def _vector_store() -> VectorStore:
    return VectorStore()


def process_document(document_id: str) -> None:
    """Extract -> clean -> chunk -> embed -> index. Safe to run in a thread."""
    validate_document_id(document_id)
    document = db_models.get_document(document_id)
    if not document:
        logger.warning("Processing requested for missing document %s", document_id)
        return
    if document["status"] == "ready":
        return

    store: VectorStore | None = None
    try:
        path = _upload_path(document)
        if not path.exists():
            raise DocumentProcessingError(
                "The original uploaded file is missing from disk. Upload it again."
            )

        settings_service = SettingsService()
        settings = settings_service.get()

        _set_status(document_id, "extracting", 10)
        extracted: ExtractedDocument = load_document(
            path,
            document_id=document_id,
            original_name=document["filename"],
        )
        extracted = clean_document(extracted)
        if not extracted.pages or not any(page.text.strip() for page in extracted.pages):
            raise EmptyDocumentError(
                "No readable text was found after extracting this document."
            )

        db_models.update_document(
            document_id,
            page_count=extracted.page_count,
            warnings=json.dumps(extracted.warnings),
        )
        _set_status(document_id, "chunking", 25)

        chunks: list[Chunk] = chunk_document(
            extracted,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
        if not chunks:
            raise EmptyDocumentError("The document did not produce any text chunks.")

        logger.info("Chunked %s into %s chunks", document["filename"], len(chunks))

        embedding_service = EmbeddingService(model=settings.embedding_model)

        def embedding_progress(done: int, total: int) -> None:
            progress = 30 + int((done / max(1, total)) * 55)
            _set_status(document_id, "embedding", progress)

        _set_status(document_id, "embedding", 30)
        embeddings = embedding_service.embed_texts(
            [chunk.chunk_text for chunk in chunks],
            batch_size=16,
            progress_callback=embedding_progress,
        )

        _set_status(document_id, "indexing", 90)
        current = db_models.get_document(document_id) or document
        store = _vector_store()
        inserted = store.replace_document_chunks(
            current,
            chunks,
            embeddings,
            embedding_model=settings.embedding_model,
        )

        _set_status(
            document_id,
            "ready",
            100,
            error=None,
            chunk_count=inserted,
            processed_at=db_models.utc_now(),
        )
        logger.info(
            "Document ready: %s (%s chunks)", document["filename"], inserted
        )
    except (DocumentExtractionError, ValidationError, EmbeddingError, VectorStoreError) as exc:
        _mark_failed(document_id, str(exc), store)
    except Exception as exc:  # noqa: BLE001 - must never leave a stuck document
        logger.exception("Unexpected ingestion failure for %s", document_id)
        _mark_failed(
            document_id,
            "Document processing failed unexpectedly. Check the application logs, "
            "then delete and re-upload the file.",
            store,
        )


def _mark_failed(
    document_id: str, message: str, store: VectorStore | None
) -> None:
    try:
        if store is not None:
            store.delete_document(document_id, missing_ok=True)
    except Exception:
        logger.warning("Could not clean partial vectors for %s", document_id, exc_info=True)
    db_models.update_document(
        document_id,
        status="failed",
        error=message[:1000],
        processed_at=db_models.utc_now(),
    )
    logger.error("Document %s failed: %s", document_id, message)


def queue_reindex(document_id: str) -> dict[str, Any]:
    """Remove old vectors and mark a document ready for background re-ingestion."""
    validate_document_id(document_id)
    document = db_models.get_document(document_id)
    if not document:
        raise DocumentNotFoundError("Document not found.")
    if document["status"] in PROCESSING_STATUSES:
        raise DocumentBusyError("This document is already being processed.")
    path = _upload_path(document)
    if not path.exists():
        raise DocumentProcessingError(
            "The original file is missing from disk. Delete this entry and upload again."
        )

    try:
        _vector_store().delete_document(document_id, missing_ok=True)
    except VectorStoreError as exc:
        raise DocumentProcessingError(str(exc)) from exc
    db_models.update_document(
        document_id,
        status="uploaded",
        progress=0,
        error=None,
        chunk_count=0,
        processed_at=None,
    )
    refreshed = db_models.get_document(document_id)
    assert refreshed is not None
    return refreshed


def reindex_document(document_id: str) -> dict[str, Any]:
    """Synchronous re-index helper used by evaluation and CLI tooling."""
    queue_reindex(document_id)
    process_document(document_id)
    refreshed = db_models.get_document(document_id)
    assert refreshed is not None
    return refreshed


def delete_document(document_id: str) -> dict[str, Any]:
    validate_document_id(document_id)
    document = db_models.get_document(document_id)
    if not document:
        raise DocumentNotFoundError("Document not found.")
    if document["status"] in PROCESSING_STATUSES:
        raise DocumentBusyError(
            "This document is still being processed. Wait for it to finish, then delete it."
        )

    try:
        _vector_store().delete_document(document_id, missing_ok=True)
    except VectorStoreError as exc:
        # Keep metadata so the user can retry; do not pretend deletion succeeded.
        raise DocumentProcessingError(str(exc)) from exc

    path = _upload_path(document)
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Could not remove upload file %s", path, exc_info=True)
        raise DocumentProcessingError(
            "The stored file is locked by another application. Close it and retry."
        ) from exc

    if not db_models.delete_document_row(document_id):
        raise DocumentNotFoundError("Document not found.")
    logger.info("Deleted document %s and its vectors", document_id)
    return document


def document_file_path(document_id: str) -> tuple[Path, dict[str, Any]]:
    validate_document_id(document_id)
    document = db_models.get_document(document_id)
    if not document:
        raise DocumentNotFoundError("Document not found.")
    path = _upload_path(document)
    if not path.exists():
        raise DocumentNotFoundError("The original file is no longer available.")
    return path, document


def content_disposition(document: dict[str, Any]) -> str:
    """Build an RFC 5987-safe inline Content-Disposition header."""
    filename = document["filename"]
    ascii_fallback = filename.encode("ascii", "replace").decode("ascii").replace('"', "")
    encoded = quote(filename, safe="")
    disposition = "inline" if document["file_type"] == "pdf" else "attachment"
    return f'{disposition}; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded}'
