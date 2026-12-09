from __future__ import annotations

import sqlite3

from fastapi import Depends, Request

from .db import get_db, now_iso
from .errors import INVALID_TOKEN, UNAUTHORIZED, err
from .security import session_row_id, sha256_hex


def get_current_org(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """Resolve the admin organization strictly from the session cookie."""
    cookie = request.cookies.get("sid")
    if not cookie:
        raise err(UNAUTHORIZED)

    row = conn.execute(
        """
        SELECT o.*
        FROM sessions s
        JOIN organizations o ON o.id = s.org_id
        WHERE s.id = ? AND s.expires_at > ?
        """,
        (session_row_id(cookie), now_iso()),
    ).fetchone()
    if row is None:
        raise err(UNAUTHORIZED)
    return dict(row)


def resolve_token_org(token: str, conn: sqlite3.Connection) -> dict:
    """Resolve an organization from an assistant token."""
    if not token or len(token) < 16:
        raise err(INVALID_TOKEN)
    row = conn.execute(
        "SELECT * FROM organizations WHERE assistant_token_hash = ?",
        (sha256_hex(token),),
    ).fetchone()
    if row is None:
        raise err(INVALID_TOKEN)
    return dict(row)


def optional_org(request: Request, conn: sqlite3.Connection) -> dict | None:
    """For HTML pages: return the org if logged in, else None (never raises)."""
    cookie = request.cookies.get("sid")
    if not cookie:
        return None
    row = conn.execute(
        """
        SELECT o.*
        FROM sessions s
        JOIN organizations o ON o.id = s.org_id
        WHERE s.id = ? AND s.expires_at > ?
        """,
        (session_row_id(cookie), now_iso()),
    ).fetchone()
    return dict(row) if row else None
