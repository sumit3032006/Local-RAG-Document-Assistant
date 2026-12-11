"""Sentence- and paragraph-aware chunking with token overlap.

Token counts use a lightweight lexical approximation (roughly one token per
word plus punctuation), which closely tracks Qwen-style tokenization for normal
prose without shipping a full tokenizer. This is documented in
``docs/architecture.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.document_loader import ExtractedDocument

_TOKEN_PATTERN = re.compile(r"\w+(?:['’\-]\w+)*|[^\w\s]")
_BLANK_LINE = re.compile(r"\n\s*\n")
# Split after sentence-ending punctuation when followed by a new sentence.
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?…])\s+(?=[\"'“”‘’(\[]?[A-Z0-9])")
_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    document_id: str
    document_name: str
    file_type: str
    page_number: int
    chunk_text: str
    token_count: int
    index: int


@dataclass
class _Unit:
    text: str
    tokens: int
    paragraph: int


def count_tokens(text: str) -> int:
    return len(_TOKEN_PATTERN.findall(text))


def _hard_split(text: str, max_tokens: int) -> list[str]:
    """Split an over-long sentence into token-bounded pieces."""
    matches = list(_TOKEN_PATTERN.finditer(text))
    if len(matches) <= max_tokens:
        return [text]
    pieces: list[str] = []
    start_char = 0
    for start in range(0, len(matches), max_tokens):
        group = matches[start : start + max_tokens]
        end_char = group[-1].end()
        piece = text[start_char:end_char].strip()
        if piece:
            pieces.append(piece)
        start_char = end_char
    return pieces


def _sentence_units(text: str, max_unit_tokens: int) -> list[_Unit]:
    units: list[_Unit] = []
    paragraphs = [part.strip() for part in _BLANK_LINE.split(text) if part.strip()]
    for paragraph_index, paragraph in enumerate(paragraphs):
        normalized = _WHITESPACE.sub(" ", paragraph).strip()
        sentences = [
            sentence.strip()
            for sentence in _SENTENCE_BOUNDARY.split(normalized)
            if sentence.strip()
        ]
        for sentence in sentences:
            for piece in _hard_split(sentence, max_unit_tokens):
                units.append(
                    _Unit(
                        text=piece,
                        tokens=max(1, count_tokens(piece)),
                        paragraph=paragraph_index,
                    )
                )
    return units


def _join_units(units: list[_Unit]) -> str:
    if not units:
        return ""
    pieces = [units[0].text]
    for previous, current in zip(units, units[1:]):
        separator = "\n\n" if current.paragraph != previous.paragraph else " "
        pieces.append(separator)
        pieces.append(current.text)
    return "".join(pieces).strip()


def _overlap_tail(units: list[_Unit], overlap_tokens: int) -> list[_Unit]:
    if overlap_tokens <= 0 or not units:
        return []
    selected: list[_Unit] = []
    total = 0
    for unit in reversed(units):
        if total + unit.tokens > overlap_tokens:
            break
        selected.append(unit)
        total += unit.tokens
    selected.reverse()
    # Never re-use the entire chunk as overlap: it would not advance.
    if len(selected) == len(units) and len(units) > 1:
        selected = selected[1:]
    return selected


def chunk_page_text(
    text: str,
    *,
    document_id: str,
    document_name: str,
    file_type: str,
    page_number: int,
    chunk_size: int,
    chunk_overlap: int,
    start_index: int = 0,
) -> list[Chunk]:
    """Split one page's text into overlapping, sentence-aligned chunks."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and smaller than chunk_size")

    units = _sentence_units(text, max_unit_tokens=chunk_size)
    if not units:
        return []

    chunks: list[Chunk] = []
    index = start_index
    position = 0

    while position < len(units):
        current: list[_Unit] = []
        token_total = 0
        cursor = position

        while cursor < len(units):
            unit = units[cursor]
            if current and token_total + unit.tokens > chunk_size:
                break
            current.append(unit)
            token_total += unit.tokens
            cursor += 1
            if token_total >= chunk_size:
                break

        if not current:  # defensive: a unit larger than chunk_size
            current = [units[position]]
            cursor = position + 1
            token_total = current[0].tokens

        chunk_text = _join_units(current)
        if chunk_text:
            chunks.append(
                Chunk(
                    chunk_id=f"{document_id}:{index}",
                    document_id=document_id,
                    document_name=document_name,
                    file_type=file_type,
                    page_number=page_number,
                    chunk_text=chunk_text,
                    token_count=count_tokens(chunk_text),
                    index=index,
                )
            )
            index += 1

        if cursor >= len(units):
            break

        overlap = _overlap_tail(current, chunk_overlap)
        next_position = cursor - len(overlap)
        # Guarantee forward progress even with pathological token counts.
        if next_position <= position:
            next_position = cursor
        position = next_position

    return chunks


def chunk_document(
    document: ExtractedDocument,
    *,
    chunk_size: int = 500,
    chunk_overlap: int = 80,
) -> list[Chunk]:
    """Chunk every page independently so page citations remain accurate."""
    chunks: list[Chunk] = []
    for page in document.pages:
        page_chunks = chunk_page_text(
            page.text,
            document_id=document.document_id,
            document_name=document.document_name,
            file_type=document.file_type,
            page_number=page.page_number,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            start_index=len(chunks),
        )
        chunks.extend(page_chunks)

    # Remove accidental duplicates introduced by tiny overlapping pages.
    seen: set[str] = set()
    unique: list[Chunk] = []
    for chunk in chunks:
        normalized = _WHITESPACE.sub(" ", chunk.chunk_text).strip().lower()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        unique.append(chunk)
    return unique
