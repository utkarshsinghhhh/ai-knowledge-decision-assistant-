from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
import uuid
from collections import defaultdict, deque

from fastapi import APIRouter, Depends

from ..ai import decompose, generate
from ..config import settings
from ..db import get_db, now_iso
from ..decisions import combiner, engine
from ..decisions.types import Combined, Decision
from ..deps import resolve_token_org
from ..errors import (
    ASSISTANT_UNAVAILABLE,
    EMPTY_QUESTION,
    QUESTION_TOO_LONG,
    RATE_LIMITED,
    err,
)
from ..models import AskIn
from ..retrieval import service as retrieval
from ..security import sha256_hex
from ..services import document_names

router = APIRouter(tags=["ask"])
log = logging.getLogger(__name__)

_buckets: dict[str, deque] = defaultdict(deque)


def _check_rate(key: str) -> None:
    now = time.time()
    bucket = _buckets[key]
    while bucket and now - bucket[0] > 60:
        bucket.popleft()
    if len(bucket) >= settings.ask_rate_limit_per_min:
        raise err(RATE_LIMITED)
    bucket.append(now)


def _persist(
    conn: sqlite3.Connection,
    *,
    org_id: str,
    question: str,
    intent: str | None,
    status: str,
    answer: str,
    references: list[dict],
    decisions: list[Decision],
    combined: Combined | None,
    retrieval_info: dict,
    degraded: bool,
    llm_ms: int,
    decisions_ms: int,
    total_ms: int,
    error: str | None = None,
) -> None:
    trace = {
        "intent": intent,
        "decisions": [d.as_dict() for d in decisions],
        "combined": combined.as_dict() if combined else None,
    }
    conn.execute(
        """
        INSERT INTO questions
          (id, org_id, question, intent, status, answer, references_json, decisions_json,
           retrieval_json, degraded, llm_ms, decisions_ms, total_ms, error, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            uuid.uuid4().hex,
            org_id,
            question,
            intent,
            status,
            answer,
            json.dumps(references, ensure_ascii=False),
            json.dumps(trace, ensure_ascii=False),
            json.dumps(retrieval_info),
            1 if degraded else 0,
            llm_ms,
            decisions_ms,
            total_ms,
            error,
            now_iso(),
        ),
    )
    conn.commit()


@router.post("/api/ask")
async def ask(payload: AskIn, conn: sqlite3.Connection = Depends(get_db)):
    started = time.perf_counter()
    org = resolve_token_org(payload.token, conn)
    org_id = org["id"]

    question = payload.question.strip()
    if not question:
        raise err(EMPTY_QUESTION)
    if len(question) > settings.max_question_chars:
        raise err(
            QUESTION_TOO_LONG,
            f"Please keep questions under {settings.max_question_chars} characters.",
            {"max_chars": settings.max_question_chars},
        )

    _check_rate(sha256_hex(payload.token)[:24])

    names = document_names(conn, org_id)

    result = retrieval.search(conn, org_id, question)
    contexts = result.contexts
    retrieval_info = {
        "retrieved": len(contexts),
        "top_vector_score": round(result.top_vector_score, 4),
        "keyword_hits": result.keyword_hits,
        "chunk_ids": [c.chunk_id for c in contexts],
        "normalized_question": result.normalized_question,
    }

    # Deterministic anti-hallucination gate: no evidence -> no LLM answer.
    if not retrieval.has_evidence(result):
        answer = generate.insufficient_message(org["name"], names)
        total_ms = int((time.perf_counter() - started) * 1000)
        _persist(
            conn,
            org_id=org_id,
            question=question,
            intent=None,
            status="insufficient",
            answer=answer,
            references=[],
            decisions=[],
            combined=None,
            retrieval_info=retrieval_info,
            degraded=False,
            llm_ms=0,
            decisions_ms=0,
            total_ms=total_ms,
        )
        return {
            "status": "insufficient",
            "answer": answer,
            "references": [],
            "decision_trace": None,
            "meta": {
                "retrieved": len(contexts),
                "top_vector_score": retrieval_info["top_vector_score"],
                "degraded": False,
                "llm_ms": 0,
                "decisions_ms": 0,
                "total_ms": total_ms,
            },
        }

    rules = engine.load_rules(conn, org_id)
    rules_by_key = {r.rule_key: r for r in rules}

    try:
        llm_started = time.perf_counter()
        analysis = await decompose.analyze(question, contexts, rules, org["name"])
        llm_after_decompose = time.perf_counter()

        selected = [rules_by_key[k] for k in analysis.decision_keys if k in rules_by_key]

        personal_decision = (
            analysis.intent == "multi_condition_decision"
            or analysis.classifier_intent == "multi_condition_decision"
        )
        decision_question = personal_decision or (
            analysis.intent == "policy" and bool(analysis.slots)
        )

        # A factual question should not inherit structured checks just because
        # the model selected a rule; decisions need a decision-shaped question.
        if not decision_question:
            selected = []

        # Deterministic safety net: a personal eligibility question with no
        # selected rule still gets the organization's structured checks.
        if not selected and decision_question:
            selected = rules[:8]

        if decision_question:
            # Always surface the decision-type variety for a personal question:
            # boolean checks plus category choice and support score.
            for kind in ("choice", "score"):
                if any(rule.kind == kind for rule in selected):
                    continue
                selected.extend(rule for rule in rules if rule.kind == kind)

        decisions_started = time.perf_counter()
        if selected:
            raw_results = await asyncio.gather(
                *[asyncio.to_thread(engine.run, rule, analysis.slots) for rule in selected],
                return_exceptions=True,
            )
            decisions: list[Decision] = []
            for rule, raw in zip(selected, raw_results):
                if isinstance(raw, BaseException):
                    decisions.append(
                        Decision(
                            rule_key=rule.rule_key,
                            kind=rule.kind,
                            label=rule.label,
                            error=str(raw),
                            explanation="This rule could not be evaluated.",
                            source=rule.source,
                        )
                    )
                else:
                    decisions.append(raw)
        else:
            decisions = []
        decisions_ms = int((time.perf_counter() - decisions_started) * 1000)

        combined = combiner.combine(decisions, analysis.missing_slots)

        answer_started = time.perf_counter()
        generated = await generate.compose(
            question=question,
            contexts=contexts,
            decisions=decisions,
            combined=combined,
            missing=analysis.missing_slots,
            org_name=org["name"],
            document_names=names,
        )
        llm_ms = int(
            ((llm_after_decompose - llm_started) + (time.perf_counter() - answer_started)) * 1000
        )
    except Exception as exc:  # pragma: no cover - unexpected orchestration failure
        log.exception("ask pipeline failed")
        total_ms = int((time.perf_counter() - started) * 1000)
        _persist(
            conn,
            org_id=org_id,
            question=question,
            intent=None,
            status="error",
            answer="",
            references=[],
            decisions=[],
            combined=None,
            retrieval_info=retrieval_info,
            degraded=True,
            llm_ms=0,
            decisions_ms=0,
            total_ms=total_ms,
            error=str(exc)[:500],
        )
        raise err(ASSISTANT_UNAVAILABLE)

    degraded = analysis.degraded or generated.degraded
    status = "insufficient" if generated.insufficient else "answered"
    total_ms = int((time.perf_counter() - started) * 1000)

    trace = {
        "intent": analysis.intent,
        "classifier_intent": analysis.classifier_intent,
        "slots": analysis.slots,
        "missing": analysis.missing_slots,
        "decisions": [d.as_dict() for d in decisions],
        "combined": combined.as_dict(),
    }

    _persist(
        conn,
        org_id=org_id,
        question=question,
        intent=analysis.intent,
        status=status,
        answer=generated.answer,
        references=generated.references,
        decisions=decisions,
        combined=combined,
        retrieval_info=retrieval_info,
        degraded=degraded,
        llm_ms=llm_ms,
        decisions_ms=decisions_ms,
        total_ms=total_ms,
        error=analysis.error,
    )

    return {
        "status": status,
        "answer": generated.answer,
        "references": generated.references,
        "decision_trace": trace if decisions or analysis.intent == "multi_condition_decision" else None,
        "meta": {
            "retrieved": len(contexts),
            "top_vector_score": retrieval_info["top_vector_score"],
            "degraded": degraded,
            "llm_ms": llm_ms,
            "decisions_ms": decisions_ms,
            "total_ms": total_ms,
        },
    }
