from __future__ import annotations

import itertools
import json
import os
import pathlib
import tempfile
import uuid
from io import BytesIO

# Configure the app before any application module imports settings.
TEST_ROOT = pathlib.Path(tempfile.mkdtemp(prefix="askdocs-tests-"))
os.environ["DATABASE_PATH"] = str(TEST_ROOT / "app.db")
os.environ["UPLOAD_DIR"] = str(TEST_ROOT / "uploads")
os.environ["BASE_URL"] = "http://testserver"
os.environ["GROQ_API_KEY"] = ""
os.environ["ASK_RATE_LIMIT_PER_MIN"] = "1000"
os.environ["LOG_LEVEL"] = "WARNING"

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.db import connect
from app.main import app
from app.retrieval import vector
from app.security import decrypt_token


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def conn():
    connection = connect()
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture()
def make_org(client):
    counter = itertools.count(1)

    def factory(name: str = "Test Organization", *, login: bool = False) -> dict:
        email = f"org{next(counter)}-{uuid.uuid4().hex[:8]}@example.test"
        password = "Test1234!"
        response = client.post(
            "/api/auth/register",
            json={"org_name": name, "email": email, "password": password},
        )
        assert response.status_code == 201, response.text
        organization = response.json()["organization"]

        connection = connect()
        try:
            row = connection.execute(
                "SELECT * FROM organizations WHERE id = ?", (organization["id"],)
            ).fetchone()
            token = decrypt_token(row["assistant_token_enc"])
        finally:
            connection.close()

        result = {
            "id": organization["id"],
            "name": organization["name"],
            "email": email,
            "password": password,
            "token": token,
        }
        if login:
            sign_in(client, result)
        return result

    return factory


def sign_in(client: TestClient, organization: dict) -> None:
    response = client.post(
        "/api/auth/login",
        json={"email": organization["email"], "password": organization["password"]},
    )
    assert response.status_code == 200, response.text


@pytest.fixture()
def add_chunks(conn):
    """Insert a synthetic document from (page, text) pairs and return its id."""

    def factory(org_id: str, filename: str, chunks: list[tuple[int, str]]) -> str:
        document_id = uuid.uuid4().hex
        pages = max(page for page, _ in chunks) if chunks else 1
        conn.execute(
            """
            INSERT INTO documents
              (id, org_id, filename, size_bytes, page_count, sha256, status, error, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'ready', NULL, datetime('now'))
            """,
            (document_id, org_id, filename, 1000, pages, uuid.uuid4().hex),
        )
        embeddings = vector.embed_texts([text for _, text in chunks])
        for index, ((page, text), embedding) in enumerate(zip(chunks, embeddings)):
            cursor = conn.execute(
                """
                INSERT INTO chunks
                  (org_id, document_id, page, chunk_index, content, embedding, created_at)
                VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
                """,
                (
                    org_id,
                    document_id,
                    page,
                    index,
                    text,
                    embedding.astype("float32").tobytes(),
                ),
            )
            conn.execute(
                """
                INSERT INTO chunks_fts (content, chunk_id, document_id, org_id, page)
                VALUES (?, ?, ?, ?, ?)
                """,
                (text, cursor.lastrowid, document_id, org_id, page),
            )
        conn.commit()
        vector.invalidate(org_id)
        return document_id

    return factory


@pytest.fixture()
def seed_rules(conn):
    from app.decisions.rules_seed import CRESCENT_RULES, NORTHFIELD_RULES

    def factory(org_id: str, which: str, documents: dict[str, str] | None = None) -> None:
        documents = documents or {}
        rules = NORTHFIELD_RULES if which == "northfield" else CRESCENT_RULES
        for rule in rules:
            filename, page = rule["source"]
            conn.execute(
                """
                INSERT INTO policy_rules
                  (id, org_id, rule_key, kind, label, config_json,
                   source_document_id, source_page, active)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    uuid.uuid4().hex,
                    org_id,
                    rule["rule_key"],
                    rule["kind"],
                    rule["label"],
                    json.dumps(rule["config"]),
                    documents.get(filename),
                    page,
                ),
            )
        conn.commit()

    return factory


def make_pdf(pages: int = 1, *, text: bool = True, label: str = "") -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    for page_number in range(1, pages + 1):
        if text:
            pdf.setFont("Helvetica", 12)
            pdf.drawString(
                72,
                760,
                f"Test policy {label} page {page_number}: students must maintain 75 percent "
                "attendance and follow the hostel rules for room changes and refunds.",
            )
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


@pytest.fixture()
def pdf_bytes():
    return make_pdf
