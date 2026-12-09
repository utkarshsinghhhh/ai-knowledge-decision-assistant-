from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Application error with a stable machine code and a human message."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}


# --- auth -------------------------------------------------------------------
UNAUTHORIZED = ("UNAUTHORIZED", "Please log in to continue.", 401)
INVALID_CREDENTIALS = ("INVALID_CREDENTIALS", "Email or password is incorrect.", 401)
EMAIL_TAKEN = ("EMAIL_TAKEN", "An account with this email already exists.", 409)
INVALID_TOKEN = (
    "INVALID_TOKEN",
    "This assistant link is invalid or has been regenerated.",
    401,
)

# --- documents --------------------------------------------------------------
EMPTY_FILE = ("EMPTY_FILE", "The uploaded file is empty.", 400)
FILE_TOO_LARGE = ("FILE_TOO_LARGE", "This PDF is larger than the limit.", 413)
NOT_A_PDF = ("NOT_A_PDF", "Only PDF files are supported.", 415)
INVALID_PDF = ("INVALID_PDF", "This file could not be read as a PDF.", 422)
ENCRYPTED_PDF = ("ENCRYPTED_PDF", "Password-protected PDFs are not supported.", 422)
NO_EXTRACTABLE_TEXT = (
    "NO_EXTRACTABLE_TEXT",
    "No selectable text was found in this PDF (scanned PDFs are not supported).",
    422,
)
PAGE_LIMIT_EXCEEDED = ("PAGE_LIMIT_EXCEEDED", "This PDF has too many pages.", 422)
DOCUMENT_LIMIT_REACHED = (
    "DOCUMENT_LIMIT_REACHED",
    "This organization has reached its document limit.",
    409,
)
DUPLICATE_DOCUMENT = (
    "DUPLICATE_DOCUMENT",
    "This exact PDF is already in your knowledge base.",
    409,
)
DOCUMENT_NOT_FOUND = ("DOCUMENT_NOT_FOUND", "Document not found.", 404)
PROCESSING_FAILED = (
    "PROCESSING_FAILED",
    "This PDF could not be processed. Please try another file.",
    500,
)

# --- ask --------------------------------------------------------------------
EMPTY_QUESTION = ("EMPTY_QUESTION", "Please type a question.", 400)
QUESTION_TOO_LONG = ("QUESTION_TOO_LONG", "Please keep questions under the limit.", 400)
RATE_LIMITED = ("RATE_LIMITED", "Too many questions — please wait a moment.", 429)
ASSISTANT_UNAVAILABLE = (
    "ASSISTANT_UNAVAILABLE",
    "The assistant is temporarily unavailable. Please try again.",
    503,
)

# --- generic ----------------------------------------------------------------
VALIDATION_ERROR = ("VALIDATION_ERROR", "Some fields are invalid.", 422)
INTERNAL_ERROR = ("INTERNAL_ERROR", "Something went wrong on our side.", 500)


def err(spec: tuple[str, str, int], message: str | None = None, details: dict | None = None) -> AppError:
    code, default_message, status = spec
    return AppError(code, message or default_message, status, details)
