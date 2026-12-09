from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..db import get_db
from ..deps import get_current_org
from ..services import usage_summary

router = APIRouter(prefix="/api/usage", tags=["usage"])


@router.get("/summary")
def summary(org: dict = Depends(get_current_org), conn: sqlite3.Connection = Depends(get_db)):
    return usage_summary(conn, org["id"], recent_limit=10)
