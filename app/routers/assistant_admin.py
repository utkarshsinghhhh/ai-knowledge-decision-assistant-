from __future__ import annotations

import html
import sqlite3

from fastapi import APIRouter, Depends

from ..db import get_db, now_iso
from ..deps import get_current_org
from ..security import decrypt_token, new_assistant_token

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


def build_payload(org: dict) -> dict:
    token = decrypt_token(org["assistant_token_enc"])
    base = ""
    from ..config import settings

    base = settings.base_url.rstrip("/")
    url = f"{base}/embed/{token}"
    iframe = (
        f'<iframe src="{url}" width="400" height="600" '
        f'style="border:0;border-radius:16px;box-shadow:0 12px 40px rgba(15,23,42,.18)" '
        f'title="{html.escape(org["name"], quote=True)} assistant" loading="lazy"></iframe>'
    )
    script = (
        f'<script src="{base}/static/js/embed.js" data-token="{token}" '
        f'data-base="{base}" defer></script>'
    )
    return {
        "assistant_url": url,
        "token_masked": f"{org['assistant_token_prefix']}…",
        "embed_snippet": iframe,
        "script_snippet": script,
        "created_at": org["created_at"],
    }


@router.get("")
def get_assistant(org: dict = Depends(get_current_org)):
    return build_payload(org)


@router.post("/regenerate")
def regenerate(
    org: dict = Depends(get_current_org),
    conn: sqlite3.Connection = Depends(get_db),
):
    assistant = new_assistant_token()
    conn.execute(
        """
        UPDATE organizations
        SET assistant_token_hash = ?, assistant_token_enc = ?, assistant_token_prefix = ?
        WHERE id = ?
        """,
        (assistant["hash"], assistant["enc"], assistant["prefix"], org["id"]),
    )
    conn.commit()
    org = dict(conn.execute("SELECT * FROM organizations WHERE id = ?", (org["id"],)).fetchone())
    payload = build_payload(org)
    payload["regenerated_at"] = now_iso()
    return payload
