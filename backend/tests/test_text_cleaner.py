from app.services.text_cleaner import clean_text


def test_collapses_spaces_but_preserves_paragraphs():
    raw = "Hello\u00a0\u200bworld   from   a\u00a0document.\r\n\r\n\r\nSecond paragraph."
    assert clean_text(raw) == "Hello world from a document.\n\nSecond paragraph."


def test_rejoins_pdf_hyphenated_line_breaks():
    assert clean_text("This is an exam-\nple of hyphenation.") == (
        "This is an example of hyphenation."
    )


def test_does_not_join_hyphen_before_uppercase():
    assert clean_text("Use GPT-\n4 for this.") == "Use GPT-\n4 for this."


def test_preserves_markdown_code_block_spacing():
    raw = "Text   here\n\n```python\nvalue  =  compute( 1,  2 )\n```\n\nAfter."
    assert "value  =  compute( 1,  2 )" in clean_text(raw, preserve_code_blocks=True)


def test_empty_text_returns_empty_string():
    assert clean_text("  \n\n ") == ""
