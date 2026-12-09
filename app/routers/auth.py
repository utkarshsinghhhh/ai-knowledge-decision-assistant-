from __future__ import annotations

import sqlite3
import uuid
from sqlite3 import IntegrityError

from fastapi import APIRouter, Depends, Request, Response

from ..config import settings
from ..db import get_db, now_iso
from ..deps import get_current_org
from ..errors import EMAIL_TAKEN, INVALID_CREDENTIALS, err
from ..models import LoginIn, RegisterIn
from ..security import (
    hash_password,
    new_assistant_token,
    new_session_token,
    session_expiry,
    session_row_id,
    verify_password,
)
from ..services import org_public, usage_summary

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _start_session(conn: sqlite3.Connection, response: Response, org_id: str) -> None:
    token = new_session_token()
    created = now_iso()
    expires = session_expiry()
    conn.execute(
        "INSERT INTO sessions (id, org_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (session_row_id(token), org_id, created, expires),
    )
    conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (created,))
    conn.commit()
    response.set_cookie(
        "sid",
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


@router.post("/register", status_code=201)
def register(payload: RegisterIn, response: Response, conn: sqlite3.Connection = Depends(get_db)):
    existing = conn.execute(
        "SELECT id FROM organizations WHERE email = ?", (payload.email,)
    ).fetchone()
    if existing:
        raise err(EMAIL_TAKEN)

    assistant = new_assistant_token()
    org_id = uuid.uuid4().hex
    try:
        conn.execute(
            """
            INSERT INTO organizations
              (id, name, email, password_hash, assistant_token_hash, assistant_token_enc,
               assistant_token_prefix, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                org_id,
                payload.org_name,
                payload.email,
                hash_password(payload.password),
                assistant["hash"],
                assistant["enc"],
                assistant["prefix"],
                now_iso(),
            ),
        )
        conn.commit()
    except IntegrityError:
        conn.rollback()
        raise err(EMAIL_TAKEN)

    _start_session(conn, response, org_id)
    org = conn.execute("SELECT * FROM organizations WHERE id = ?", (org_id,)).fetchone()
    return {"organization": org_public(dict(org))}


@router.post("/login")
def login(payload: LoginIn, response: Response, conn: sqlite3.Connection = Depends(get_db)):
    row = conn.execute(
        "SELECT * FROM organizations WHERE email = ?", (payload.email,)
    ).fetchone()
    if row is None or not verify_password(payload.password, row["password_hash"]):
        raise err(INVALID_CREDENTIALS)
    _start_session(conn, response, row["id"])
    return {"organization": org_public(dict(row))}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, conn: sqlite3.Connection = Depends(get_db)):
    cookie = request.cookies.get("sid")
    if cookie:
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_row_id(cookie),))
        conn.commit()
    response.delete_cookie("sid", path="/")
    return Response(status_code=204)


@router.get("/me")
def me(org: dict = Depends(get_current_org), conn: sqlite3.Connection = Depends(get_db)):
    return {"organization": org_public(org), "usage": usage_summary(conn, org["id"])}
