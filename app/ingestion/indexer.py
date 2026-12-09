from __future__ import annotations

import hashlib
import sqlite3
import uuid

from ..config import settings
from ..db import now_iso
from ..errors import (
    DOCUMENT_LIMIT_REACHED,
    DUPLICATE_DOCUMENT,
    NO_EXTRACTABLE_TEXT,
    PROCESSING_FAILED,
    err,
)
from ..retrieval import normalize, vector
from .chunker import chunk_page
from .pdf import validate_and_extract


def ingest_document(
    conn: sqlite3.Connection,
    org_id: str,
    filename: str,
    data: bytes,
) -> dict:
    """Validate, parse, chunk, embed and index a PDF for one organization."""
    count = conn.execute(
        "SELECT COUNT(*) FROM documents WHERE org_id = ?", (org_id,)
    ).fetchone()[0]
    if count >= settings.max_documents:
        raise err(
            DOCUMENT_LIMIT_REACHED,
            f"You already have {count} documents. "
            f"The limit is {settings.max_documents} per organization — delete one to upload another.",
            {"document_count": count, "max_documents": settings.max_documents},
        )

    sha = hashlib.sha256(data).hexdigest()
    duplicate = conn.execute(
        "SELECT filename FROM documents WHERE org_id = ? AND sha256 = ?",
        (org_id, sha),
    ).fetchone()
    if duplicate is not None:
        raise err(
            DUPLICATE_DOCUMENT,
            f"\"{duplicate['filename']}\" is already in your knowledge base.",
        )

    pages = validate_and_extract(data, filename)

    chunk_rows: list[tuple[int, str]] = []
    for page_number, page_text in enumerate(pages, start=1):
        for content in chunk_page(page_text):
            chunk_rows.append((page_number, content))

    if not chunk_rows:
        raise err(NO_EXTRACTABLE_TEXT)

    try:
        embeddings = vector.embed_texts([content for _, content in chunk_rows])
    except Exception as exc:  # pragma: no cover - model/dependency failure
        raise err(PROCESSING_FAILED, "The embedding model could not process this PDF.") from exc

    document_id = uuid.uuid4().hex
    directory = settings.upload_path / org_id
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{document_id}.pdf"
    target.write_bytes(data)

    created_at = now_iso()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO documents
              (id, org_id, filename, size_bytes, page_count, sha256, status, error, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'ready', NULL, ?)
            """,
            (document_id, org_id, filename, len(data), len(pages), sha, created_at),
        )
        for index, ((page_number, content), embedding) in enumerate(zip(chunk_rows, embeddings)):
            cursor = conn.execute(
                """
                INSERT INTO chunks
                  (org_id, document_id, page, chunk_index, content, embedding, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    org_id,
                    document_id,
                    page_number,
                    index,
                    content,
                    embedding.astype("float32").tobytes(),
                    created_at,
                ),
            )
            conn.execute(
                """
                INSERT INTO chunks_fts (content, chunk_id, document_id, org_id, page)
                VALUES (?, ?, ?, ?, ?)
                """,
                (content, cursor.lastrowid, document_id, org_id, page_number),
            )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        target.unlink(missing_ok=True)
        if hasattr(exc, "code"):
            raise
        raise err(PROCESSING_FAILED) from exc

    vector.invalidate(org_id)
    normalize.invalidate(org_id)

    return {
        "id": document_id,
        "filename": filename,
        "size_bytes": len(data),
        "page_count": len(pages),
        "status": "ready",
        "chunks": len(chunk_rows),
        "created_at": created_at,
    }
