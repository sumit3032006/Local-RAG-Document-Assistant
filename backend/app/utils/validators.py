"""Path, filename and upload validation helpers."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path, PurePath

from app.schemas import SUPPORTED_EXTENSIONS

_SAFE_ID = re.compile(r"^[0-9a-fA-F-]{16,64}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

FILE_TYPE_LABELS = {
    "pdf": "PDF",
    "docx": "DOCX",
    "txt": "TXT",
    "md": "Markdown",
}


class ValidationError(ValueError):
    """User-facing validation failure."""


def sanitize_filename(raw_name: str | None, fallback: str = "document") -> str:
    """Return a display-safe basename without path components."""
    if not raw_name:
        return fallback
    # Browsers may send C:\fakepath\... or POSIX paths.
    name = raw_name.replace("\\", "/").split("/")[-1]
    name = unicodedata.normalize("NFC", name)
    name = _CONTROL_CHARS.sub("", name).strip().strip(".")
    if not name:
        return fallback
    # Keep the extension, trim an excessively long stem.
    suffix = PurePath(name).suffix
    stem = name[: -len(suffix)] if suffix else name
    stem = stem[:180].rstrip()
    name = f"{stem}{suffix[:10]}"
    return name or fallback


def get_extension(filename: str) -> str:
    return Path(filename).suffix.lower()


def validate_extension(filename: str) -> str:
    suffix = get_extension(filename)
    if suffix not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(ext.upper().lstrip(".") for ext in SUPPORTED_EXTENSIONS)
        raise ValidationError(
            f"Unsupported file type '{suffix or 'unknown'}'. Supported types: {supported}."
        )
    return suffix.lstrip(".")


def validate_size(size_bytes: int, max_mb: int) -> None:
    if size_bytes <= 0:
        raise ValidationError("The uploaded file is empty.")
    max_bytes = max_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise ValidationError(
            f"File is {size_bytes / 1024 / 1024:.1f} MB. "
            f"The maximum allowed size is {max_mb} MB."
        )


def validate_document_id(document_id: str) -> str:
    if not _SAFE_ID.match(document_id):
        raise ValidationError("Invalid document identifier.")
    return document_id


def require_within_directory(path: Path, directory: Path) -> Path:
    """Resolve *path* and ensure it remains inside *directory*."""
    resolved = path.resolve()
    root = directory.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValidationError("Invalid file path.") from exc
    return resolved


def stored_filename_for(document_id: str, extension: str) -> str:
    """Server-controlled upload filename. Never derived from user input."""
    return f"{document_id}.{extension}"
