"""End-to-end /api/ask behaviour without a live LLM.

The test environment sets GROQ_API_KEY="", so decomposition falls back to the
deterministic classifier and answer generation falls back to extractive mode.
That exercises the real retrieval, evidence gate, persistence and decision
orchestration. For the LLM-shaped parts (slots and composed prose) we monkeypatch
the two AI entry points and assert the deterministic pipeline still produces the
verdict, trace and citations.
"""

from __future__ import annotations

import json
import time

import app.routers.ask as ask_router
from app.ai.decompose import Analysis
from app.ai.generate import AnswerResult
from app.config import settings
from app.db import connect


def error_code(response) -> str | None:
    try:
        return (response.json().get("error") or {}).get("code")
    except ValueError:
        return None


def ask(client, token: str, question: str):
    return client.post("/api/ask", json={"token": token, "question": question})


def login(client, org: dict) -> None:
    response = client.post(
        "/api/auth/login",
        json={"email": org["email"], "password": org["password"]},
    )
    assert response.status_code == 200, response.text


def fake_analysis(slots: dict, keys: list[str] | None = None):
    keys = keys or [
        "merit_gpa_min",
        "merit_year_min",
        "merit_attendance_min",
        "merit_no_full_scholarship",
    ]

    async def analyze(question, contexts, rules, org_name):
        return Analysis(
            intent="multi_condition_decision",
            classifier_intent="multi_condition_decision",
            slots=slots,
            decision_keys=keys,
            missing_slots=[],
        )

    return analyze


def fake_compose(answer: str = "Grounded answer from the policy."):
    async def compose(**kwargs):
        contexts = kwargs["contexts"]
        first = contexts[0]
        return AnswerResult(
            answer=answer,
            references=[
                {
                    "document": first.filename,
                    "page": first.page,
                    "chunk_id": first.chunk_id,
                    "snippet": first.content[:180],
                }
            ],
        )

    return compose


def test_direct_fact_is_answered_with_page_citation(client, make_org, add_chunks):
    org = make_org()
    add_chunks(
        org["id"],
        "Student_Handbook.pdf",
        [
            (
                3,
                "What is the minimum attendance requirement? Students must maintain "
                "75 percent attendance in every registered course to sit the final "
                "examination.",
            )
        ],
    )

    response = ask(client, org["token"], "What is the minimum attendance requirement?")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["status"] == "answered"
    assert "75" in body["answer"]
    assert body["decision_trace"] is None
    assert body["references"]
    reference = body["references"][0]
    assert reference["document"] == "Student_Handbook.pdf"
    assert reference["page"] == 3
    assert "75" in reference["snippet"]
    assert reference["chunk_id"] > 0

    meta = body["meta"]
    assert meta["retrieved"] >= 1
    assert meta["degraded"] is True
    assert meta["llm_ms"] >= 0
    assert meta["decisions_ms"] >= 0
    assert meta["total_ms"] >= 0


def test_empty_knowledge_base_refuses_and_cites_nothing(client, make_org):
    org = make_org()
    response = ask(
        client,
        org["token"],
        "What is the deadline for the 2027 exchange program to Japan?",
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["status"] == "insufficient"
    assert body["references"] == []
    assert body["decision_trace"] is None
    assert "won't guess" in body["answer"]
    assert body["meta"]["retrieved"] == 0

    conn = connect()
    try:
        row = conn.execute(
            "SELECT * FROM questions WHERE org_id = ? ORDER BY created_at DESC LIMIT 1",
            (org["id"],),
        ).fetchone()
    finally:
        conn.close()
    assert row["status"] == "insufficient"
    assert json.loads(row["references_json"]) == []
    assert row["llm_ms"] == 0


def test_unrelated_knowledge_base_refuses(client, make_org, add_chunks):
    org = make_org()
    add_chunks(
        org["id"],
        "Library_Policy.pdf",
        [
            (
                1,
                "Library borrowing policy: a student may borrow four books for "
                "fourteen days. An overdue fine of five rupees per day applies.",
            )
        ],
    )
    response = ask(
        client,
        org["token"],
        "What is the deadline for the 2027 exchange program to Japan?",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "insufficient"
    assert body["references"] == []


def test_empty_question_is_rejected(client, make_org):
    org = make_org()
    for question in ("", "   ", "\n\t "):
        response = ask(client, org["token"], question)
        assert response.status_code == 400, response.text
        assert error_code(response) == "EMPTY_QUESTION"


def test_long_question_is_rejected(client, make_org):
    org = make_org()
    response = ask(client, org["token"], "a" * (settings.max_question_chars + 1))
    assert response.status_code == 400
    assert error_code(response) == "QUESTION_TOO_LONG"
    assert response.json()["error"]["details"]["max_chars"] == settings.max_question_chars

    # The Pydantic hard cap produces the generic validation error.
    response = ask(client, org["token"], "a" * 2001)
    assert response.status_code == 422
    assert error_code(response) == "VALIDATION_ERROR"


def test_invalid_and_short_tokens_are_rejected(client, make_org):
    org = make_org()
    response = ask(client, "x" * 40, "What is the policy?")
    assert response.status_code == 401
    assert error_code(response) == "INVALID_TOKEN"

    response = ask(client, "short", "What is the policy?")
    assert response.status_code == 422
    assert error_code(response) == "VALIDATION_ERROR"

    response = client.post("/api/ask", json={"question": "What is the policy?"})
    assert response.status_code == 422
    assert error_code(response) == "VALIDATION_ERROR"


def test_rate_limit_returns_429(client, make_org, monkeypatch):
    monkeypatch.setattr(settings, "ask_rate_limit_per_min", 1)
    org = make_org()

    first = ask(client, org["token"], "hello")
    assert first.status_code == 200, first.text

    second = ask(client, org["token"], "hello again")
    assert second.status_code == 429
    assert error_code(second) == "RATE_LIMITED"


def test_usage_summary_records_the_question(client, make_org, add_chunks):
    org = make_org()
    add_chunks(
        org["id"],
        "Student_Handbook.pdf",
        [(2, "What is the minimum attendance requirement? It is 75 percent attendance.")],
    )
    response = ask(client, org["token"], "What is the minimum attendance requirement?")
    assert response.status_code == 200

    login(client, org)
    summary = client.get("/api/usage/summary").json()
    assert summary["questions_total"] == 1
    assert summary["answered"] == 1
    assert summary["insufficient"] == 0
    assert summary["errors"] == 0
    assert summary["recent"][0]["status"] == "answered"
    assert summary["recent"][0]["reference_count"] >= 1


def test_decision_pipeline_answers_q6_eligible(
    client, make_org, add_chunks, seed_rules, monkeypatch
):
    org = make_org("Northfield")
    question = (
        "I'm a 3rd year student with CGPA 8.4 and 82% attendance, holding a sports "
        "top-up. Am I eligible for the merit scholarship?"
    )
    document_id = add_chunks(
        org["id"],
        "Scholarship_Rules_2026.pdf",
        [
            (
                1,
                question
                + " Policy: merit scholarship requires CGPA 8.0 or above, second year "
                "or above, attendance 75 percent or above, and no other full-tuition "
                "scholarship. The sports top-up is allowed.",
            )
        ],
    )
    seed_rules(
        org["id"],
        "northfield",
        {"Scholarship_Rules_2026.pdf": document_id},
    )
    monkeypatch.setattr(
        ask_router.decompose,
        "analyze",
        fake_analysis(
            {
                "gpa": 8.4,
                "year": 3,
                "attendance_pct": 82,
                "existing_scholarships": ["sports_topup"],
            }
        ),
    )
    monkeypatch.setattr(ask_router.generate, "compose", fake_compose())

    response = ask(client, org["token"], question)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["status"] == "answered"
    assert body["references"][0]["document"] == "Scholarship_Rules_2026.pdf"
    trace = body["decision_trace"]
    assert trace is not None
    assert trace["intent"] == "multi_condition_decision"
    assert trace["combined"]["verdict"] == "eligible"
    assert trace["combined"]["category"] == "merit"
    assert trace["combined"]["score"]["band"] == "strong"
    assert trace["combined"]["score"]["value"] == 75.8
    assert {decision["kind"] for decision in trace["decisions"]} == {
        "boolean",
        "choice",
        "score",
    }
    assert all(
        decision["source"] == "Scholarship_Rules_2026.pdf — Page 1"
        for decision in trace["decisions"]
    )

    conn = connect()
    try:
        row = conn.execute(
            "SELECT * FROM questions WHERE org_id = ? AND question = ? "
            "ORDER BY created_at DESC LIMIT 1",
            (org["id"], question),
        ).fetchone()
    finally:
        conn.close()
    stored = json.loads(row["decisions_json"])
    assert stored["combined"]["verdict"] == "eligible"
    assert row["status"] == "answered"


def test_decision_pipeline_answers_q7_not_eligible(
    client, make_org, add_chunks, seed_rules, monkeypatch
):
    org = make_org("Northfield")
    question = (
        "I'm in 1st year with CGPA 8.9 and 90% attendance. "
        "Can I get the merit scholarship?"
    )
    document_id = add_chunks(
        org["id"],
        "Scholarship_Rules_2026.pdf",
        [
            (
                1,
                question
                + " Policy: merit scholarship requires second year or above, CGPA 8.0 "
                "or above and attendance 75 percent or above.",
            )
        ],
    )
    seed_rules(
        org["id"],
        "northfield",
        {"Scholarship_Rules_2026.pdf": document_id},
    )
    monkeypatch.setattr(
        ask_router.decompose,
        "analyze",
        fake_analysis(
            {
                "gpa": 8.9,
                "year": 1,
                "attendance_pct": 90,
                "existing_scholarships": [],
            }
        ),
    )
    monkeypatch.setattr(ask_router.generate, "compose", fake_compose())

    response = ask(client, org["token"], question)
    assert response.status_code == 200, response.text
    trace = response.json()["decision_trace"]
    assert trace["combined"]["verdict"] == "not_eligible"
    assert any(
        "Second year" in label for label in trace["combined"]["failed"]
    ), trace["combined"]


def test_independent_decisions_run_in_parallel(
    client, make_org, add_chunks, seed_rules, monkeypatch
):
    org = make_org("Northfield")
    question = "I'm a 3rd year student with CGPA 8.4. Am I eligible?"
    document_id = add_chunks(
        org["id"],
        "Scholarship_Rules_2026.pdf",
        [
            (
                1,
                question
                + " Policy: merit scholarship requires CGPA 8.0 or above and "
                "second year or above.",
            )
        ],
    )
    seed_rules(
        org["id"],
        "northfield",
        {"Scholarship_Rules_2026.pdf": document_id},
    )
    monkeypatch.setattr(
        ask_router.decompose,
        "analyze",
        fake_analysis({"gpa": 8.4, "year": 3, "attendance_pct": 82}),
    )
    monkeypatch.setattr(ask_router.generate, "compose", fake_compose())

    real_run = ask_router.engine.run

    def slow_run(rule, slots):
        time.sleep(0.2)
        return real_run(rule, slots)

    monkeypatch.setattr(ask_router.engine, "run", slow_run)

    response = ask(client, org["token"], question)
    assert response.status_code == 200, response.text
    body = response.json()
    # Six rules at 0.2s each would be >1.2s if executed serially.
    assert len(body["decision_trace"]["decisions"]) >= 6
    assert body["meta"]["decisions_ms"] < 900, body["meta"]
