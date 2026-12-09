from __future__ import annotations

import pathlib
import sqlite3

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from ..config import settings
from ..db import get_db
from ..decisions.engine import load_rules
from ..deps import optional_org, resolve_token_org, get_current_org
from ..errors import AppError
from ..routers.assistant_admin import build_payload
from ..services import document_names, document_rows, usage_summary

BASE = pathlib.Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE / "templates"))

router = APIRouter(tags=["pages"])


def _ctx(request: Request, org: dict | None = None, **extra) -> dict:
    return {
        "request": request,
        "org": org,
        "base_url": settings.base_url.rstrip("/"),
        "max_documents": settings.max_documents,
        "max_pages": settings.max_pages,
        "max_file_mb": settings.max_file_mb,
        **extra,
    }


def _suggestions(rules) -> list[str]:
    keys = {r.rule_key for r in rules}
    if "merit_gpa_min" in keys:
        return [
            "What is the minimum CGPA for a merit scholarship?",
            "I'm in 3rd year with CGPA 8.4 and a sports top-up — am I eligible for merit?",
            "What is the hostel curfew?",
        ]
    if "mcm_gpa_min" in keys:
        return [
            "What is the deadline for a full fee refund?",
            "I'm a final-year student with CGPA 8.7 and family income 5.2 lakh. What can I get?",
            "How many books can I borrow?",
        ]
    return [
        "What does this knowledge base cover?",
        "How do I apply?",
    ]


@router.get("/", response_class=HTMLResponse)
def landing(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    org = optional_org(request, conn)
    return templates.TemplateResponse(request, "landing.html", _ctx(request, org))


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    if optional_org(request, conn):
        return RedirectResponse("/dashboard", status_code=303)
    return templates.TemplateResponse(request, "auth.html", _ctx(request, mode="login"))


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    if optional_org(request, conn):
        return RedirectResponse("/dashboard", status_code=303)
    return templates.TemplateResponse(request, "auth.html", _ctx(request, mode="register"))


def _require(request: Request, conn: sqlite3.Connection):
    org = optional_org(request, conn)
    if org is None:
        return None, RedirectResponse("/login", status_code=303)
    return org, None


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    org, redirect = _require(request, conn)
    if redirect:
        return redirect
    summary = usage_summary(conn, org["id"])
    docs = document_rows(conn, org["id"])
    return templates.TemplateResponse(
        request,
        "dashboard/overview.html",
        _ctx(request, org, active="overview", summary=summary, documents=docs[:3]),
    )


@router.get("/dashboard/knowledge", response_class=HTMLResponse)
def knowledge(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    org, redirect = _require(request, conn)
    if redirect:
        return redirect
    docs = document_rows(conn, org["id"])
    return templates.TemplateResponse(
        request,
        "dashboard/knowledge.html",
        _ctx(request, org, active="knowledge", documents=docs),
    )


@router.get("/dashboard/assistant", response_class=HTMLResponse)
def assistant(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    org, redirect = _require(request, conn)
    if redirect:
        return redirect
    payload = build_payload(org)
    docs = document_rows(conn, org["id"])
    return templates.TemplateResponse(
        request,
        "dashboard/assistant.html",
        _ctx(
            request,
            org,
            active="assistant",
            assistant=payload,
            document_count=len(docs),
        ),
    )


@router.get("/dashboard/usage", response_class=HTMLResponse)
def usage_page(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    org, redirect = _require(request, conn)
    if redirect:
        return redirect
    summary = usage_summary(conn, org["id"], recent_limit=20)
    return templates.TemplateResponse(
        request,
        "dashboard/usage.html",
        _ctx(request, org, active="usage", summary=summary),
    )


@router.get("/embed/{token}", response_class=HTMLResponse)
def embed(token: str, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    try:
        org = resolve_token_org(token, conn)
    except AppError:
        return templates.TemplateResponse(
            request,
            "embed.html",
            _ctx(request, None, invalid=True, token="", suggestions=[]),
            status_code=404,
        )

    docs = document_names(conn, org["id"])
    rules = load_rules(conn, org["id"])
    return templates.TemplateResponse(
        request,
        "embed.html",
        _ctx(
            request,
            org,
            invalid=False,
            token=token,
            document_count=len(docs),
            suggestions=_suggestions(rules),
        ),
    )


@router.get("/demo/embed-demo.html", response_class=HTMLResponse)
def demo(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return templates.TemplateResponse(request, "demo.html", _ctx(request))
