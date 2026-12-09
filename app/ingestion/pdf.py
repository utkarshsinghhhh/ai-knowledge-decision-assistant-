from __future__ import annotations

from io import BytesIO

from pypdf import PdfReader

from ..config import settings
from ..errors import (
    EMPTY_FILE,
    ENCRYPTED_PDF,
    FILE_TOO_LARGE,
    INVALID_PDF,
    NO_EXTRACTABLE_TEXT,
    NOT_A_PDF,
    PAGE_LIMIT_EXCEEDED,
    err,
)

_PDF_MAGIC = b"%PDF-"
_HEADER_SCAN = 1024
_MIN_WORDS = 20


def validate_and_extract(data: bytes, filename: str = "") -> list[str]:
    """Validate a PDF against all limits and return page-wise text (1-based order)."""
    if not data:
        raise err(EMPTY_FILE)
    if len(data) > settings.max_file_bytes:
        raise err(
            FILE_TOO_LARGE,
            f"\"{filename or 'This file'}\" is {len(data) / 1024 / 1024:.1f} MB. "
            f"The limit is {settings.max_file_mb} MB.",
            {"max_mb": settings.max_file_mb, "size_bytes": len(data)},
        )
    if _PDF_MAGIC not in data[:_HEADER_SCAN]:
        raise err(NOT_A_PDF, "This file is not a PDF (missing %PDF header).")

    try:
        reader = PdfReader(BytesIO(data), strict=False)
    except Exception:
        raise err(INVALID_PDF)

    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except Exception:
            unlocked = 0
        if not unlocked:
            raise err(ENCRYPTED_PDF)

    try:
        page_count = len(reader.pages)
    except Exception:
        raise err(INVALID_PDF)

    if page_count == 0:
        raise err(INVALID_PDF, "This PDF has no pages.")
    if page_count > settings.max_pages:
        raise err(
            PAGE_LIMIT_EXCEEDED,
            f"This PDF has {page_count} pages. The limit is {settings.max_pages} pages.",
            {"page_count": page_count, "max_pages": settings.max_pages},
        )

    pages: list[str] = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            pages.append("")

    word_count = sum(len(p.split()) for p in pages)
    if word_count < _MIN_WORDS:
        raise err(
            NO_EXTRACTABLE_TEXT,
            "No selectable text was found in this PDF. Scanned/image-only PDFs "
            "are not supported — please upload a text-based PDF.",
            {"word_count": word_count},
        )

    return pages
