from __future__ import annotations

import sqlite3

from .config import settings


def org_public(org: dict) -> dict:
    return {"id": org["id"], "name": org["name"], "email": org["email"]}


def document_rows(conn: sqlite3.Connection, org_id: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT d.id, d.filename, d.size_bytes, d.page_count, d.status, d.error, d.created_at,
               (SELECT COUNT(*) FROM chunks c WHERE c.document_id = d.id) AS chunks
        FROM documents d
        WHERE d.org_id = ?
        ORDER BY d.created_at DESC
        """,
        (org_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def document_names(conn: sqlite3.Connection, org_id: str, limit: int = 6) -> list[str]:
    rows = conn.execute(
        "SELECT filename FROM documents WHERE org_id = ? ORDER BY created_at DESC LIMIT ?",
        (org_id, limit),
    ).fetchall()
    return [r["filename"] for r in rows]


def usage_summary(conn: sqlite3.Connection, org_id: str, recent_limit: int = 6) -> dict:
    counts = {"answered": 0, "insufficient": 0, "error": 0}
    for row in conn.execute(
        "SELECT status, COUNT(*) AS n FROM questions WHERE org_id = ? GROUP BY status",
        (org_id,),
    ).fetchall():
        counts[row["status"]] = int(row["n"])

    avg = conn.execute(
        "SELECT AVG(total_ms) AS avg_ms FROM questions WHERE org_id = ? AND total_ms IS NOT NULL",
        (org_id,),
    ).fetchone()["avg_ms"]

    doc_count = conn.execute(
        "SELECT COUNT(*) AS n FROM documents WHERE org_id = ?", (org_id,)
    ).fetchone()["n"]
    rule_count = conn.execute(
        "SELECT COUNT(*) AS n FROM policy_rules WHERE org_id = ? AND active = 1", (org_id,)
    ).fetchone()["n"]

    recent_rows = conn.execute(
        """
        SELECT question, status, created_at, total_ms,
               json_array_length(COALESCE(references_json, '[]')) AS reference_count
        FROM questions
        WHERE org_id = ?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (org_id, recent_limit),
    ).fetchall()

    total = sum(counts.values())
    return {
        "questions_total": total,
        "answered": counts["answered"],
        "insufficient": counts["insufficient"],
        "errors": counts["error"],
        "avg_latency_ms": int(avg) if avg else 0,
        "documents": int(doc_count),
        "documents_limit": settings.max_documents,
        "rules": int(rule_count),
        "recent": [dict(r) for r in recent_rows],
    }
