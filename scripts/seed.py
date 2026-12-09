"""Create the two demo organizations, ingest their PDFs and seed policy rules.

Usage:
    python -m scripts.seed             # idempotent: creates what is missing
    python -m scripts.seed --reset     # wipe data first, then seed

Demo credentials (password is the same for both):
    admin@northfield.edu / Demo1234!
    admin@crescent.ac.in / Demo1234!
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sqlite3
import uuid

from app.config import settings
from app.db import connect, init_db, now_iso
from app.decisions.rules_seed import CRESCENT_RULES, NORTHFIELD_RULES
from app.ingestion.indexer import ingest_document
from app.security import decrypt_token, hash_password, new_assistant_token

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "sample_data"
PASSWORD = "Demo1234!"

DEMO_ORGS = [
    {
        "id": "org_northfield",
        "name": "Northfield University",
        "email": "admin@northfield.edu",
        "folder": "northfield",
        "rules": NORTHFIELD_RULES,
    },
    {
        "id": "org_crescent",
        "name": "Crescent Institute of Technology",
        "email": "admin@crescent.ac.in",
        "folder": "crescent",
        "rules": CRESCENT_RULES,
    },
]


def ensure_sample_pdfs() -> None:
    missing = [d for d in DEMO_ORGS if not any((OUT / d["folder"]).glob("*.pdf"))]
    if missing:
        # reportlab is only needed to *generate* the PDFs; the repo already ships
        # them, so keep the import lazy and the runtime requirements light.
        try:
            from scripts.make_sample_pdfs import main as make_sample_pdfs
        except ModuleNotFoundError as exc:  # pragma: no cover - dev-only path
            raise SystemExit(
                "Sample PDFs are missing and generating them needs 'reportlab'.\n"
                "Run: pip install -r requirements-dev.txt && python -m scripts.seed"
            ) from exc
        print("Generating sample PDFs…")
        make_sample_pdfs()


def reset_data() -> None:
    for path in (
        settings.db_path,
        settings.db_path.with_name(settings.db_path.name + "-wal"),
        settings.db_path.with_name(settings.db_path.name + "-shm"),
    ):
        path.unlink(missing_ok=True)
    uploads = settings.upload_path
    if uploads.exists():
        for item in sorted(uploads.rglob("*"), reverse=True):
            if item.is_file():
                item.unlink(missing_ok=True)
            elif item.is_dir():
                item.rmdir()
        uploads.rmdir()
    print("Removed the existing database and uploads.")


def upsert_org(conn: sqlite3.Connection, spec: dict) -> dict:
    row = conn.execute(
        "SELECT * FROM organizations WHERE email = ?", (spec["email"],)
    ).fetchone()

    if row is None:
        assistant = new_assistant_token()
        conn.execute(
            """
            INSERT INTO organizations
              (id, name, email, password_hash, assistant_token_hash, assistant_token_enc,
               assistant_token_prefix, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                spec["id"],
                spec["name"],
                spec["email"],
                hash_password(PASSWORD),
                assistant["hash"],
                assistant["enc"],
                assistant["prefix"],
                now_iso(),
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM organizations WHERE id = ?", (spec["id"],)
        ).fetchone()
        print(f"Created organization: {spec['name']}")
    else:
        # Keep the demo password stable across re-seeds without rotating the token.
        conn.execute(
            "UPDATE organizations SET name = ?, password_hash = ? WHERE id = ?",
            (spec["name"], hash_password(PASSWORD), row["id"]),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM organizations WHERE id = ?", (row["id"],)
        ).fetchone()
        print(f"Using existing organization: {spec['name']}")

    return dict(row)


def ingest_folder(conn: sqlite3.Connection, org_id: str, folder: pathlib.Path) -> dict[str, str]:
    """Ingest every PDF once. Returns filename -> document id."""
    mapping: dict[str, str] = {}
    existing = {
        row["filename"]: row["id"]
        for row in conn.execute(
            "SELECT id, filename FROM documents WHERE org_id = ?", (org_id,)
        ).fetchall()
    }

    for path in sorted(folder.glob("*.pdf")):
        if path.name in existing:
            mapping[path.name] = existing[path.name]
            continue
        document = ingest_document(conn, org_id, path.name, path.read_bytes())
        mapping[path.name] = document["id"]
        print(f"  indexed {path.name} ({document['page_count']} pages, {document['chunks']} chunks)")

    return mapping


def seed_rules(
    conn: sqlite3.Connection,
    org_id: str,
    rules: list[dict],
    documents: dict[str, str],
) -> None:
    conn.execute("DELETE FROM policy_rules WHERE org_id = ?", (org_id,))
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
                json.dumps(rule["config"], ensure_ascii=False),
                documents.get(filename),
                page,
            ),
        )
    conn.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the AskDocs demo data.")
    parser.add_argument("--reset", action="store_true", help="delete the database and uploads first")
    args = parser.parse_args()

    if args.reset:
        reset_data()

    ensure_sample_pdfs()
    init_db()

    conn = connect()
    try:
        print(f"Database: {settings.db_path}")
        for spec in DEMO_ORGS:
            org = upsert_org(conn, spec)
            documents = ingest_folder(conn, org["id"], OUT / spec["folder"])
            seed_rules(conn, org["id"], spec["rules"], documents)
            token = decrypt_token(org["assistant_token_enc"])
            base = settings.base_url.rstrip("/")

            print(f"  login:       {spec['email']} / {PASSWORD}")
            print(f"  assistant:   {base}/embed/{token}")
            print(f"  dashboard:   {base}/login")
            print(f"  documents:   {len(documents)} | rules: {len(spec['rules'])}")
            print()

        print("Seed complete. Start the server with:")
        print("    uvicorn app.main:app --reload")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
