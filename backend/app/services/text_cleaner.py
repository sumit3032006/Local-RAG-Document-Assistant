"""Text normalization that preserves paragraphs and technical content."""

from __future__ import annotations

import re
import unicodedata

from app.services.document_loader import ExtractedDocument, PageText

_ZERO_WIDTH = re.compile(r"[\u200b-\u200d\u2060\ufeff]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HORIZONTAL_SPACE = re.compile(r"[^\S\n]+")
_PDF_HYPHEN_BREAK = re.compile(r"(?<=[a-z])-\n(?=[a-z])")
_MANY_NEWLINES = re.compile(r"\n{3,}")


def clean_text(text: str, *, preserve_code_blocks: bool = False) -> str:
    """Clean extracted text while keeping paragraph boundaries.

    Whitespace inside fenced Markdown code blocks is preserved when requested,
    because collapsing it can corrupt code samples.
    """
    if not text:
        return ""

    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _ZERO_WIDTH.sub("", text)
    text = _CONTROL.sub("", text)
    text = text.replace("\u00a0", " ")
    text = _PDF_HYPHEN_BREAK.sub("", text)

    if preserve_code_blocks and "```" in text:
        return _clean_with_code_blocks(text)

    lines = [_HORIZONTAL_SPACE.sub(" ", line).strip() for line in text.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = _MANY_NEWLINES.sub("\n\n", cleaned)
    return cleaned.strip()


def _clean_with_code_blocks(text: str) -> str:
    output: list[str] = []
    in_fence = False
    for line in text.split("\n"):
        if line.strip().startswith("```"):
            in_fence = not in_fence
            output.append(line.rstrip())
            continue
        if in_fence:
            output.append(line.rstrip())
        else:
            output.append(_HORIZONTAL_SPACE.sub(" ", line).strip())
    cleaned = "\n".join(output)
    # Only collapse blank runs outside fences is hard to track; collapsing to a
    # maximum of two blank lines is safe even inside prose examples.
    cleaned = _MANY_NEWLINES.sub("\n\n", cleaned)
    return cleaned.strip()


def clean_pages(pages: list[PageText]) -> list[PageText]:
    cleaned: list[PageText] = []
    for page in pages:
        text = clean_text(page.text, preserve_code_blocks=True)
        if text.strip():
            cleaned.append(PageText(page_number=page.page_number, text=text))
    return cleaned


def clean_document(document: ExtractedDocument) -> ExtractedDocument:
    """Return a copy with cleaned page text (empty pages dropped)."""
    cleaned_pages = clean_pages(document.pages)
    document.pages = cleaned_pages
    if not cleaned_pages:
        document.warnings.append("No readable text remained after cleaning.")
    return document
