"""Generate the deterministic PDF fixture used by the evaluation suite.

Run with the application environment:

    backend\\.venv\\Scripts\\python.exe evaluation\\make_fixtures.py

The PDF deliberately places the answer on page 2 so citation page numbers can
be checked. Scanned/image-only PDFs are covered by backend unit tests instead.
"""

from __future__ import annotations

from pathlib import Path

import fitz

DOCUMENTS = Path(__file__).resolve().parent / "documents"

PAGES = [
    (
        "Field Guide - Sample Handling\n\n"
        "This guide covers routine handling of environmental samples.\n\n"
        "1. Label every container with the site code, date and sampler initials.\n"
        "2. Record the container mass on the intake sheet.\n"
        "3. Place the container in the transport tray; do not stack trays.\n"
        "4. Deliver the tray to the intake desk within one hour of collection.\n\n"
        "Page 1 of 2"
    ),
    (
        "Field Guide - Cold Storage\n\n"
        "Samples that require cold storage must be kept at -80 degrees Celsius.\n"
        "Move them directly from the transport cooler to the freezer.\n\n"
        "Log the transfer in the freezer binder. Include the date, time, site code\n"
        "and the name of the person who performed the transfer.\n\n"
        "If the freezer temperature is above -70 degrees Celsius, notify the\n"
        "laboratory supervisor immediately.\n\n"
        "Page 2 of 2"
    ),
]


def main() -> None:
    DOCUMENTS.mkdir(parents=True, exist_ok=True)
    output = DOCUMENTS / "field-guide.pdf"
    document = fitz.open()
    for text in PAGES:
        page = document.new_page(width=595, height=842)  # A4
        page.insert_textbox(
            fitz.Rect(64, 64, 531, 778),
            text,
            fontsize=12,
            fontname="helv",
            lineheight=1.5,
        )
    document.set_metadata(
        {
            "title": "Field Guide - Sample Handling",
            "author": "Local RAG Document Assistant evaluation",
            "subject": "Synthetic evaluation document",
            "creator": "evaluation/make_fixtures.py",
        }
    )
    document.save(str(output), garbage=4, deflate=True)
    document.close()
    print(f"Wrote {output} ({output.stat().st_size} bytes, {len(PAGES)} pages)")


if __name__ == "__main__":
    main()
