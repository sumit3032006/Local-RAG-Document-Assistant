"""Page-aware text extraction for PDF, DOCX, TXT and Markdown files."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import pymupdf as fitz  # PyMuPDF
from docx import Document as DocxDocument
from docx.opc.exceptions import PackageNotFoundError

from app.config import get_config
from app.utils.logger import get_logger
from app.utils.validators import get_extension

logger = get_logger(__name__)


class DocumentExtractionError(Exception):
    """Base class for user-presentable extraction failures."""


class UnsupportedFileTypeError(DocumentExtractionError):
    pass


class EmptyDocumentError(DocumentExtractionError):
    pass


class ScannedPdfError(DocumentExtractionError):
    pass


class CorruptDocumentError(DocumentExtractionError):
    pass


class EncryptedDocumentError(DocumentExtractionError):
    pass


class DocumentTooLargeError(DocumentExtractionError):
    pass


@dataclass(frozen=True)
class PageText:
    """Text from a single PDF page, or the whole non-paginated document."""

    page_number: int
    text: str


@dataclass
class ExtractedDocument:
    document_id: str
    document_name: str
    file_type: str
    pages: list[PageText] = field(default_factory=list)
    page_count: int | None = None
    has_page_numbers: bool = False
    warnings: list[str] = field(default_factory=list)

    @property
    def character_count(self) -> int:
        return sum(len(page.text) for page in self.pages)

    @property
    def empty_pages(self) -> list[int]:
        return [
            page.page_number
            for page in self.pages
            if page.page_number > 0 and not page.text.strip()
        ]


def _read_text_file(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")

    # Null bytes are a strong signal of a binary file masquerading as text.
    if b"\x00" in data[:2048]:
        raise CorruptDocumentError(
            "This text file contains binary data and cannot be read as plain text."
        )

    for encoding in ("utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue

    # Latin-1 never fails decoding; replacement is limited to uncommon bytes.
    return data.decode("latin-1", errors="replace")


def _extract_pdf(
    path: Path, document_id: str, display_name: str
) -> ExtractedDocument:
    config = get_config()
    try:
        pdf = fitz.open(path)
    except Exception as exc:
        raise CorruptDocumentError(
            "The PDF could not be opened. It may be corrupted or not a real PDF."
        ) from exc

    try:
        if pdf.needs_pass:
            raise EncryptedDocumentError(
                "This PDF is password-protected. Remove the password and upload it again."
            )
        page_count = pdf.page_count
        if page_count == 0:
            raise EmptyDocumentError("The PDF contains no pages.")
        if page_count > config.max_pdf_pages:
            raise DocumentTooLargeError(
                f"The PDF has {page_count} pages; the limit is {config.max_pdf_pages}."
            )

        pages: list[PageText] = []
        for index in range(page_count):
            try:
                text = pdf.load_page(index).get_text("text", sort=True)
            except Exception:  # A single damaged page should not kill the upload.
                logger.warning("Could not extract text from page %s of %s", index + 1, path)
                text = ""
            pages.append(PageText(page_number=index + 1, text=text))
    finally:
        pdf.close()

    extraction = ExtractedDocument(
        document_id=document_id,
        document_name=display_name,
        file_type="pdf",
        pages=pages,
        page_count=page_count,
        has_page_numbers=True,
    )

    if sum(len(page.text.strip()) for page in pages) < 20:
        raise ScannedPdfError(
            "This PDF has no extractable text. It is likely a scanned document; "
            "OCR is required before it can be used."
        )

    empty = extraction.empty_pages
    if empty:
        extraction.warnings.append(
            f"{len(empty)} page(s) contained no extractable text: "
            + ", ".join(str(page) for page in empty[:10])
            + ("..." if len(empty) > 10 else "")
        )
    return extraction


def _docx_body_text(document: DocxDocument) -> str:
    """Read paragraphs and tables in their original body order."""
    parts: list[str] = []
    try:
        blocks: Iterable = document.iter_inner_content()
    except AttributeError:  # pragma: no cover - very old python-docx
        blocks = document.paragraphs

    for block in blocks:
        if hasattr(block, "text") and not hasattr(block, "rows"):
            text = block.text.strip()
            if text:
                parts.append(text)
            continue

        # Table: render rows readably, preserving cell boundaries.
        try:
            for row in block.rows:
                cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
        except Exception:
            logger.warning("Skipping a malformed DOCX table", exc_info=True)
    return "\n\n".join(parts)


def _extract_docx(
    path: Path, document_id: str, display_name: str
) -> ExtractedDocument:
    try:
        document = DocxDocument(str(path))
    except PackageNotFoundError as exc:
        raise CorruptDocumentError(
            "The DOCX file could not be opened. It may be corrupted."
        ) from exc
    except Exception as exc:
        raise CorruptDocumentError(
            "The DOCX file could not be read. It may be corrupted or password-protected."
        ) from exc

    text = _docx_body_text(document)
    if not text.strip():
        raise EmptyDocumentError("The DOCX document contains no readable text.")

    # DOCX has no fixed page layout, so page numbers are deliberately omitted
    # rather than fabricated. Page-level search remains available for PDFs.
    return ExtractedDocument(
        document_id=document_id,
        document_name=display_name,
        file_type="docx",
        pages=[PageText(page_number=0, text=text)],
        page_count=None,
        has_page_numbers=False,
        warnings=["DOCX files do not store fixed page numbers; citations show the file only."],
    )


def _extract_plain_text(
    path: Path, document_id: str, display_name: str, file_type: str
) -> ExtractedDocument:
    try:
        text = _read_text_file(path)
    except DocumentExtractionError:
        raise
    except Exception as exc:
        raise CorruptDocumentError(
            "The text file could not be read."
        ) from exc

    if not text.strip():
        raise EmptyDocumentError("The document contains no readable text.")

    return ExtractedDocument(
        document_id=document_id,
        document_name=display_name,
        file_type=file_type,
        pages=[PageText(page_number=0, text=text)],
        page_count=None,
        has_page_numbers=False,
    )


def load_document(
    path: str | Path,
    *,
    document_id: str,
    original_name: str,
) -> ExtractedDocument:
    """Extract a supported document, preserving page boundaries for PDFs."""
    file_path = Path(path)
    if not file_path.exists() or not file_path.is_file():
        raise CorruptDocumentError("The uploaded file could not be found.")

    extension = get_extension(original_name)
    if extension == ".pdf":
        result = _extract_pdf(file_path, document_id, original_name)
    elif extension == ".docx":
        result = _extract_docx(file_path, document_id, original_name)
    elif extension == ".txt":
        result = _extract_plain_text(file_path, document_id, original_name, "txt")
    elif extension == ".md":
        result = _extract_plain_text(file_path, document_id, original_name, "md")
    else:
        raise UnsupportedFileTypeError(
            f"Unsupported file type: {extension or 'unknown'}."
        )

    config = get_config()
    if result.character_count > config.max_extracted_chars:
        raise DocumentTooLargeError(
            "The document contains too much text to process. "
            f"The limit is {config.max_extracted_chars:,} characters."
        )

    logger.info(
        "Extracted %s (%s), %s page(s), %s characters",
        original_name,
        result.file_type,
        result.page_count or "unpaginated",
        result.character_count,
    )
    return result
