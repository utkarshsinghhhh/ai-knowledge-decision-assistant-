from __future__ import annotations

import asyncio
import pathlib
import sqlite3

from fastapi import APIRouter, Depends, File, UploadFile

from ..config import settings
from ..db import get_db
from ..deps import get_current_org
from ..errors import DOCUMENT_NOT_FOUND, EMPTY_FILE, FILE_TOO_LARGE, err
from ..ingestion.indexer import ingest_document
from ..retrieval import normalize, vector
from ..services import document_rows

router = APIRouter(prefix="/api/documents", tags=["documents"])

_READ_CHUNK = 1 << 20


def _limits() -> dict:
    return {
        "max_documents": settings.max_documents,
        "max_pages": settings.max_pages,
        "max_size_mb": settings.max_file_mb,
    }


@router.get("")
def list_documents(org: dict = Depends(get_current_org), conn: sqlite3.Connection = Depends(get_db)):
    return {
        "limits": _limits(),
        "documents": document_rows(conn, org["id"]),
    }


@router.post("", status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    org: dict = Depends(get_current_org),
    conn: sqlite3.Connection = Depends(get_db),
):
    filename = pathlib.Path(file.filename or "document.pdf").name[:120] or "document.pdf"

    buffer = bytearray()
    while True:
        chunk = await file.read(_READ_CHUNK)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > settings.max_file_bytes:
            raise err(
                FILE_TOO_LARGE,
                f"\"{filename}\" is larger than {settings.max_file_mb} MB.",
                {"max_mb": settings.max_file_mb},
            )
    if not buffer:
        raise err(EMPTY_FILE)

    document = await asyncio.to_thread(
        ingest_document, conn, org["id"], filename, bytes(buffer)
    )
    return {"document": document}


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: str,
    org: dict = Depends(get_current_org),
    conn: sqlite3.Connection = Depends(get_db),
):
    row = conn.execute(
        "SELECT id FROM documents WHERE id = ? AND org_id = ?",
        (document_id, org["id"]),
    ).fetchone()
    if row is None:
        raise err(DOCUMENT_NOT_FOUND)

    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "DELETE FROM chunks_fts WHERE document_id = ? AND org_id = ?",
            (document_id, org["id"]),
        )
        conn.execute(
            "DELETE FROM chunks WHERE document_id = ? AND org_id = ?",
            (document_id, org["id"]),
        )
        conn.execute(
            "DELETE FROM documents WHERE id = ? AND org_id = ?",
            (document_id, org["id"]),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    (settings.upload_path / org["id"] / f"{document_id}.pdf").unlink(missing_ok=True)
    vector.invalidate(org["id"])
    normalize.invalidate(org["id"])
    return None
