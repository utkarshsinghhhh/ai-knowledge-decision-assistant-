"""Upload validation and the per-organization document limits.

The limits are part of the assignment contract: max 10 PDFs per organization,
max 20 pages per PDF and max 10 MB per PDF. These tests drive the real upload
endpoint with real (tiny) PDFs and assert every guard rail.
"""

from __future__ import annotations

from app.config import settings


def error_code(response) -> str | None:
    try:
        return (response.json().get("error") or {}).get("code")
    except ValueError:
        return None


def upload(client, filename: str, data: bytes):
    return client.post(
        "/api/documents",
        files={"file": (filename, data, "application/pdf")},
    )


def test_document_limits_are_reported(client, make_org):
    org = make_org(login=True)
    response = client.get("/api/documents")
    assert response.status_code == 200
    body = response.json()
    assert body["documents"] == []
    assert body["limits"] == {
        "max_documents": settings.max_documents,
        "max_pages": settings.max_pages,
        "max_size_mb": settings.max_file_mb,
    }


def test_empty_file_is_rejected(client, make_org):
    make_org(login=True)
    response = upload(client, "empty.pdf", b"")
    assert response.status_code == 400
    assert error_code(response) == "EMPTY_FILE"


def test_non_pdf_is_rejected(client, make_org):
    make_org(login=True)
    response = upload(client, "notes.txt", b"this is definitely not a pdf")
    assert response.status_code == 415
    assert error_code(response) == "NOT_A_PDF"


def test_corrupt_pdf_is_rejected(client, make_org):
    make_org(login=True)
    response = upload(client, "broken.pdf", b"%PDF-1.4\nthis is not a real pdf body")
    assert response.status_code == 422
    assert error_code(response) == "INVALID_PDF"


def test_scanned_pdf_without_text_is_rejected(client, make_org, pdf_bytes):
    make_org(login=True)
    response = upload(client, "scan.pdf", pdf_bytes(pages=1, text=False))
    assert response.status_code == 422
    assert error_code(response) == "NO_EXTRACTABLE_TEXT"


def test_page_limit_is_enforced(client, make_org, pdf_bytes):
    make_org(login=True)
    response = upload(
        client, "long.pdf", pdf_bytes(pages=settings.max_pages + 1, label="long")
    )
    assert response.status_code == 422
    assert error_code(response) == "PAGE_LIMIT_EXCEEDED"
    details = response.json()["error"]["details"]
    assert details["page_count"] == settings.max_pages + 1
    assert details["max_pages"] == settings.max_pages

    # Exactly the limit is accepted.
    response = upload(
        client, "at-limit.pdf", pdf_bytes(pages=settings.max_pages, label="limit")
    )
    assert response.status_code == 201, response.text
    assert response.json()["document"]["page_count"] == settings.max_pages


def test_size_limit_is_enforced(client, make_org):
    make_org(login=True)
    oversized = b"%PDF-" + b"0" * (settings.max_file_bytes + 1)
    response = upload(client, "huge.pdf", oversized)
    assert response.status_code == 413
    assert error_code(response) == "FILE_TOO_LARGE"


def test_duplicate_pdf_is_rejected_per_org(client, make_org, pdf_bytes):
    make_org(login=True)
    data = pdf_bytes(pages=1, label="duplicate")
    first = upload(client, "policy.pdf", data)
    assert first.status_code == 201, first.text
    first_id = first.json()["document"]["id"]

    second = upload(client, "policy-copy.pdf", data)
    assert second.status_code == 409
    assert error_code(second) == "DUPLICATE_DOCUMENT"
    assert "policy.pdf" in second.json()["error"]["message"]

    listed = client.get("/api/documents").json()["documents"]
    assert [row["id"] for row in listed] == [first_id]


def test_document_limit_is_enforced(client, make_org, pdf_bytes):
    make_org(login=True)
    for index in range(settings.max_documents):
        response = upload(
            client, f"policy-{index}.pdf", pdf_bytes(pages=1, label=f"doc-{index}")
        )
        assert response.status_code == 201, response.text

    response = upload(client, "one-too-many.pdf", pdf_bytes(pages=1, label="overflow"))
    assert response.status_code == 409
    assert error_code(response) == "DOCUMENT_LIMIT_REACHED"
    details = response.json()["error"]["details"]
    assert details["document_count"] == settings.max_documents

    listed = client.get("/api/documents").json()["documents"]
    assert len(listed) == settings.max_documents


def test_upload_then_delete_removes_document_and_stored_file(client, make_org, pdf_bytes):
    org = make_org(login=True)
    response = upload(client, "deletable.pdf", pdf_bytes(pages=2, label="delete"))
    assert response.status_code == 201, response.text
    document = response.json()["document"]
    assert document["status"] == "ready"
    assert document["page_count"] == 2
    assert document["chunks"] >= 1

    stored = settings.upload_path / org["id"] / f"{document['id']}.pdf"
    assert stored.exists()

    listed = client.get("/api/documents").json()["documents"]
    assert listed[0]["id"] == document["id"]
    assert listed[0]["chunks"] >= 1

    deleted = client.delete(f"/api/documents/{document['id']}")
    assert deleted.status_code == 204
    assert not stored.exists()
    assert client.get("/api/documents").json()["documents"] == []

    missing = client.delete(f"/api/documents/{document['id']}")
    assert missing.status_code == 404
    assert error_code(missing) == "DOCUMENT_NOT_FOUND"
