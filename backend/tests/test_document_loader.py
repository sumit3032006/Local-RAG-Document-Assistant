from __future__ import annotations

import pymupdf as fitz
import pytest
from docx import Document

from app.services.document_loader import (
    CorruptDocumentError,
    EmptyDocumentError,
    EncryptedDocumentError,
    ScannedPdfError,
    UnsupportedFileTypeError,
    load_document,
)


def _pdf(path, pages: list[str], password: str | None = None):
    document = fitz.open()
    for text in pages:
        page = document.new_page()
        page.insert_text((72, 72), text, fontsize=11)
    if password:
        document.save(
            str(path),
            encryption=fitz.PDF_ENCRYPT_AES_256,
            owner_pw="owner",
            user_pw=password,
        )
    else:
        document.save(str(path))
    document.close()


def test_pdf_extraction_preserves_pages(tmp_path):
    path = tmp_path / "guide.pdf"
    _pdf(path, ["Introduction to vector databases.", "Retrieval uses cosine similarity."])

    result = load_document(path, document_id="doc-1", original_name="guide.pdf")

    assert result.file_type == "pdf"
    assert result.page_count == 2
    assert result.has_page_numbers is True
    assert [page.page_number for page in result.pages] == [1, 2]
    assert "vector databases" in result.pages[0].text
    assert "cosine similarity" in result.pages[1].text


def test_scanned_pdf_is_rejected_with_ocr_explanation(tmp_path):
    path = tmp_path / "scan.pdf"
    _pdf(path, [""])
    with pytest.raises(ScannedPdfError, match="OCR"):
        load_document(path, document_id="doc-1", original_name="scan.pdf")


def test_encrypted_pdf_is_rejected(tmp_path):
    path = tmp_path / "secret.pdf"
    _pdf(path, ["Secret content that is protected."], password="secret")
    with pytest.raises(EncryptedDocumentError, match="password"):
        load_document(path, document_id="doc-1", original_name="secret.pdf")


def test_corrupt_pdf_has_friendly_error(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"this is not a pdf")
    with pytest.raises(CorruptDocumentError):
        load_document(path, document_id="doc-1", original_name="broken.pdf")


def test_docx_extracts_paragraphs_and_tables(tmp_path):
    path = tmp_path / "notes.docx"
    document = Document()
    document.add_heading("Architecture", level=1)
    document.add_paragraph("Local inference keeps documents private.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Model"
    table.cell(0, 1).text = "Qwen 2.5"
    document.save(path)

    result = load_document(path, document_id="doc-2", original_name="notes.docx")

    assert result.file_type == "docx"
    assert result.page_count is None
    assert result.has_page_numbers is False
    assert result.pages[0].page_number == 0
    assert "Local inference" in result.pages[0].text
    assert "Qwen 2.5" in result.pages[0].text
    assert any("do not store fixed page numbers" in warning for warning in result.warnings)


def test_txt_utf8_and_cp1252_fallback(tmp_path):
    utf8_path = tmp_path / "utf8.txt"
    utf8_path.write_text("Résumé and café — local only.", encoding="utf-8")
    utf8_result = load_document(utf8_path, document_id="a", original_name="utf8.txt")
    assert "café" in utf8_result.pages[0].text

    cp_path = tmp_path / "cp.txt"
    cp_path.write_bytes("Café notes".encode("cp1252"))
    cp_result = load_document(cp_path, document_id="b", original_name="cp.txt")
    assert "Café" in cp_result.pages[0].text


def test_markdown_is_supported(tmp_path):
    path = tmp_path / "readme.md"
    path.write_text("# Title\n\nSome **markdown** content.", encoding="utf-8")
    result = load_document(path, document_id="c", original_name="readme.md")
    assert result.file_type == "md"
    assert "**markdown**" in result.pages[0].text


def test_empty_and_unsupported_documents(tmp_path):
    empty = tmp_path / "empty.txt"
    empty.write_text("   \n\n", encoding="utf-8")
    with pytest.raises(EmptyDocumentError):
        load_document(empty, document_id="a", original_name="empty.txt")

    unsupported = tmp_path / "data.csv"
    unsupported.write_text("a,b", encoding="utf-8")
    with pytest.raises(UnsupportedFileTypeError):
        load_document(unsupported, document_id="b", original_name="data.csv")
