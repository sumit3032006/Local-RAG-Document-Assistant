from __future__ import annotations

from pathlib import Path

import pytest

from app.utils.validators import (
    ValidationError,
    require_within_directory,
    sanitize_filename,
    stored_filename_for,
    validate_document_id,
    validate_extension,
    validate_size,
)


def test_sanitize_filename_strips_paths_and_control_chars():
    assert sanitize_filename(r"C:\fakepath\report.pdf") == "report.pdf"
    assert sanitize_filename("../../evil\u0000.txt") == "evil.txt"
    assert sanitize_filename(None) == "document"


def test_extension_validation():
    assert validate_extension("report.PDF") == "pdf"
    with pytest.raises(ValidationError):
        validate_extension("script.exe")
    with pytest.raises(ValidationError):
        validate_extension("no-extension")


def test_size_validation():
    with pytest.raises(ValidationError, match="empty"):
        validate_size(0, 25)
    with pytest.raises(ValidationError, match="maximum"):
        validate_size(26 * 1024 * 1024, 25)
    validate_size(1024, 25)


def test_document_id_validation_rejects_traversal():
    validate_document_id("123e4567-e89b-12d3-a456-426614174000")
    with pytest.raises(ValidationError):
        validate_document_id("../../etc/passwd")


def test_path_traversal_is_blocked(tmp_path):
    root = tmp_path / "uploads"
    root.mkdir()
    inside = root / "file.txt"
    inside.write_text("safe")
    assert require_within_directory(inside, root) == inside.resolve()

    with pytest.raises(ValidationError):
        require_within_directory(tmp_path / "outside.txt", root)


def test_stored_filename_is_server_controlled():
    assert stored_filename_for("abc-123", "pdf") == "abc-123.pdf"
