"""Document upload endpoint."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile

from app.api.documents import document_response
from app.config import get_config
from app.rag import ingestion
from app.schemas import DocumentOut, UploadResponse
from app.utils.logger import get_logger
from app.utils.validators import ValidationError, sanitize_filename, validate_extension

logger = get_logger(__name__)
router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.post(
    "/upload",
    response_model=UploadResponse,
    status_code=201,
    summary="Upload a document and start background indexing",
)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
) -> UploadResponse:
    config = get_config()
    display_name = sanitize_filename(file.filename)
    try:
        validate_extension(display_name)
    except ValidationError as exc:
        await file.close()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    max_bytes = config.max_upload_mb * 1024 * 1024
    try:
        data = await file.read(max_bytes + 1)
    finally:
        await file.close()

    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {config.max_upload_mb} MB upload limit.",
        )

    try:
        document = ingestion.save_upload(data, file.filename)
    except ingestion.DuplicateDocumentError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(exc),
                "document": document_response(exc.existing).model_dump(),
            },
        ) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ingestion.DocumentProcessingError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except OSError as exc:
        logger.exception("Upload write failed")
        raise HTTPException(
            status_code=507,
            detail="The file could not be saved. Check available disk space.",
        ) from exc

    public = document_response(document)
    background_tasks.add_task(ingestion.process_document, document["id"])
    return UploadResponse(document=public, message="Uploaded. Indexing has started.")
