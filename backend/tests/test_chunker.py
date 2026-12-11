from __future__ import annotations

import re

import pytest

from app.services.chunker import chunk_document, chunk_page_text, count_tokens
from app.services.document_loader import ExtractedDocument, PageText

TOKEN = re.compile(r"\w+(?:['’\-]\w+)*|[^\w\s]")


def _document() -> ExtractedDocument:
    page_one = " ".join(
        f"Sentence {i} explains retrieval augmented generation in detail." for i in range(30)
    )
    page_two = " ".join(
        f"Fact {i} covers local vector storage and persistent embeddings." for i in range(20)
    )
    return ExtractedDocument(
        document_id="doc-1",
        document_name="guide.pdf",
        file_type="pdf",
        pages=[PageText(1, page_one), PageText(2, page_two)],
        page_count=2,
        has_page_numbers=True,
    )


def test_chunks_have_required_metadata_and_unique_ids():
    chunks = chunk_document(_document(), chunk_size=60, chunk_overlap=12)
    assert len(chunks) > 2
    for chunk in chunks:
        assert chunk.document_id == "doc-1"
        assert chunk.document_name == "guide.pdf"
        assert chunk.page_number in (1, 2)
        assert chunk.chunk_text.strip()
        assert chunk.chunk_id.startswith("doc-1:")
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)
    assert {chunk.page_number for chunk in chunks} == {1, 2}


def test_chunks_respect_token_budget():
    chunks = chunk_document(_document(), chunk_size=50, chunk_overlap=10)
    assert all(chunk.token_count <= 55 for chunk in chunks)


def test_overlap_exists_between_chunks_on_same_page():
    chunks = chunk_document(_document(), chunk_size=45, chunk_overlap=15)
    first, second = chunks[0], chunks[1]
    assert first.page_number == second.page_number == 1
    first_tokens = [token.lower() for token in TOKEN.findall(first.chunk_text)]
    second_tokens = [token.lower() for token in TOKEN.findall(second.chunk_text)]
    assert any(
        first_tokens[-size:] == second_tokens[:size] for size in range(4, 16)
    )


def test_pages_are_chunked_independently():
    chunks = chunk_document(_document(), chunk_size=500, chunk_overlap=80)
    for chunk in chunks:
        assert not ("Sentence" in chunk.chunk_text and "Fact" in chunk.chunk_text)


def test_empty_text_produces_no_chunks():
    assert chunk_page_text(
        "   ",
        document_id="d",
        document_name="x.txt",
        file_type="txt",
        page_number=0,
        chunk_size=100,
        chunk_overlap=10,
    ) == []


def test_invalid_overlap_is_rejected():
    with pytest.raises(ValueError):
        chunk_page_text(
            "Some text.",
            document_id="d",
            document_name="x.txt",
            file_type="txt",
            page_number=0,
            chunk_size=100,
            chunk_overlap=100,
        )


def test_long_sentence_is_hard_split():
    text = " ".join(f"word{i}" for i in range(300))
    chunks = chunk_page_text(
        text,
        document_id="d",
        document_name="x.txt",
        file_type="txt",
        page_number=0,
        chunk_size=40,
        chunk_overlap=5,
    )
    assert len(chunks) > 3
    assert all(chunk.token_count <= 45 for chunk in chunks)


def test_count_tokens_is_lexical_approximation():
    assert count_tokens("Retrieval-augmented generation works.") >= 4
