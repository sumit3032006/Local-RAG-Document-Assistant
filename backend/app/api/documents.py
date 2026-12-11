"""Document listing, metadata, download and deletion."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import FileResponse

from app.database import models as db_models
from app.rag import ingestion
from app.schemas import (
    DocumentListResponse,
    DocumentOut,
    MessageResponse,
    ReindexResponse,
)
from app.utils.validators import ValidationError

router = APIRouter(prefix="/api/documents", tags=["documents"])

MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}


def document_response(document: dict) -> DocumentOut:
    return DocumentOut(**db_models.serialize_document(document))


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Document not found.")


def _get_document_or_404(document_id: str) -> dict:
    try:
        document = db_models.get_document(document_id)
    except ValidationError as exc:
        raise _not_found() from exc
    if not document:
        raise _not_found()
    return document


@router.get("", response_model=DocumentListResponse)
def list_documents() -> DocumentListResponse:
    documents = [
        document_response(item) for item in db_models.list_documents()
    ]
    return DocumentListResponse(documents=documents, total=len(documents))


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: str) -> DocumentOut:
    return document_response(_get_document_or_404(document_id))


@router.delete("/{document_id}", response_model=MessageResponse)
def delete_document(document_id: str) -> MessageResponse:
    try:
        deleted = ingestion.delete_document(document_id)
    except ingestion.DocumentNotFoundError as exc:
        raise _not_found() from exc
    except ingestion.DocumentBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ingestion.DocumentProcessingError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValidationError as exc:
        raise _not_found() from exc
    return MessageResponse(
        message=f"'{deleted['filename']}' and its indexed vectors were deleted."
    )


@router.post("/{document_id}/reindex", response_model=ReindexResponse, status_code=202)
def reindex_document(
    document_id: str, background_tasks: BackgroundTasks
) -> ReindexResponse:
    try:
        document = ingestion.queue_reindex(document_id)
    except ingestion.DocumentNotFoundError as exc:
        raise _not_found() from exc
    except ingestion.DocumentBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ingestion.DocumentProcessingError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValidationError as exc:
        raise _not_found() from exc

    background_tasks.add_task(ingestion.process_document, document_id)
    return ReindexResponse(
        document=document_response(document),
        message="Re-indexing started.",
    )


@router.get("/{document_id}/file", summary="Open or download the original file")
def get_document_file(document_id: str) -> FileResponse:
    try:
        path, document = ingestion.document_file_path(document_id)
    except ingestion.DocumentNotFoundError as exc:
        raise _not_found() from exc
    except ValidationError as exc:
        raise _not_found() from exc

    media_type = MEDIA_TYPES.get(document["file_type"], "application/octet-stream")
    headers = {
        "Content-Disposition": ingestion.content_disposition(document),
        "Cache-Control": "private, max-age=0, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    return FileResponse(
        path=Path(path),
        media_type=media_type,
        filename=None,
        headers=headers,
    )
