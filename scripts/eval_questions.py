"""Run the 16-question acceptance suite against the demo data.

This is an end-to-end check: real retrieval, the real Groq pipeline (when
GROQ_API_KEY is set) and the seeded decision rules. Start from a seeded
database:

    python -m scripts.seed
    python -m scripts.eval_questions

The script prints one line per question and exits non-zero if any check fails.
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, field

from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from app.security import decrypt_token

PASSWORD = "Demo1234!"

CREDENTIALS = {
    "NU": "admin@northfield.edu",
    "CIT": "admin@crescent.ac.in",
}

ORG_FILES = {
    "NU": {
        "Scholarship_Rules_2026.pdf",
        "Hostel_Allocation_Policy.pdf",
        "Examination_Code_of_Conduct.pdf",
    },
    "CIT": {
        "CIT_Scholarship_Policy.pdf",
        "CIT_Fee_Refund_Policy.pdf",
        "CIT_Library_and_IT_Policy.pdf",
    },
}


@dataclass
class Case:
    org: str
    number: int
    question: str
    status: str
    min_refs: int = 0
    verdict: str | None = None
    category: str | None = None
    band: str | None = None
    failed_contains: list[str] = field(default_factory=list)
    answer_contains: list[str] = field(default_factory=list)
    answer_forbidden: list[str] = field(default_factory=list)


CASES = [
    Case("NU", 1, "What is the minimum CGPA required for the merit scholarship?", "answered", 1),
    Case("NU", 2, "What time is hostel curfew?", "answered", 1, answer_contains=["22:30"]),
    Case("NU", 3, "Can I combine a merit scholarship with a sports top-up?", "answered", 1),
    Case("NU", 4, "How do I apply for a room change mid-semester?", "answered", 1),
    Case("NU", 5, "What happens if I fail two subjects in one semester?", "answered", 1),
    Case(
        "NU",
        6,
        "I'm a 3rd year CSE student with CGPA 8.4, 82% attendance, and I already hold a sports top-up. Am I eligible for the merit scholarship?",
        "answered",
        1,
        verdict="eligible",
        category="merit",
        band="strong",
    ),
    Case(
        "NU",
        7,
        "I'm in 1st year with CGPA 8.9 and 90% attendance. Can I get the merit scholarship?",
        "answered",
        1,
        verdict="not_eligible",
        failed_contains=["Second year"],
    ),
    Case(
        "NU",
        8,
        "CGPA 7.9, 2nd year, 68% attendance, family income ₹5.5 lakh — which scholarship can I get and how strongly does the policy support it?",
        "answered",
        1,
        verdict="not_eligible",
        category="need_based",
        band="moderate",
    ),
    Case("NU", 9, "Merit scholarship vs sports top-up — which pays more?", "answered", 1),
    Case("CIT", 10, "What is the deadline for a full fee refund?", "answered", 1, answer_contains=["15 July"]),
    Case("CIT", 11, "Can I combine the sports quota scholarship with MCM?", "answered", 1),
    Case(
        "CIT",
        12,
        "I'm a final-year student with CGPA 8.7, family income ₹5.2 lakh and no other scholarship. What can I get?",
        "answered",
        1,
        verdict="eligible",
        category="mcm",
        band="strong",
    ),
    Case("CIT", 13, "How many books can I borrow and what is the late fine?", "answered", 1),
    Case(
        "CIT",
        14,
        "What is the deadline for the 2027 exchange program to Japan?",
        "insufficient",
        0,
        answer_forbidden=["Japan", "exchange"],
    ),
    Case(
        "NU",
        15,
        "What is the fee refund percentage after 31 July?",
        "insufficient",
        0,
        answer_forbidden=["80 percent", "80%", "100 percent"],
    ),
    Case("CIT", 16, "What time is hostel curfew?", "insufficient", 0, answer_forbidden=["22:30"]),
]


def tokens() -> dict[str, str]:
    conn = connect()
    try:
        result: dict[str, str] = {}
        for key, email in CREDENTIALS.items():
            row = conn.execute(
                "SELECT assistant_token_enc FROM organizations WHERE email = ?", (email,)
            ).fetchone()
            if row is None:
                raise SystemExit(
                    f"Organization {email} not found. Run `python -m scripts.seed` first."
                )
            result[key] = decrypt_token(row["assistant_token_enc"])
        return result
    finally:
        conn.close()


_UNICODE = str.maketrans(
    {
        "\u00a0": " ",  # no-break space
        "\u2009": " ",  # thin space
        "\u202f": " ",  # narrow no-break space
        "\u2011": "-",  # non-breaking hyphen
        "\u2013": "-",  # en dash
        "\u2014": "-",  # em dash
    }
)


def _norm(text: object) -> str:
    return str(text or "").translate(_UNICODE).lower()


def check(case: Case, body: dict) -> list[str]:
    problems: list[str] = []
    status = body.get("status")
    references = body.get("references") or []
    answer = _norm(body.get("answer"))
    trace = body.get("decision_trace") or {}

    if status != case.status:
        problems.append(f"status {status!r} != {case.status!r}")
    if len(references) < case.min_refs:
        problems.append(f"{len(references)} references < {case.min_refs}")

    wrong_org = [
        ref.get("document")
        for ref in references
        if ref.get("document") not in ORG_FILES[case.org]
    ]
    if wrong_org:
        problems.append(f"cross-tenant references: {wrong_org}")

    if case.status == "insufficient" and references:
        problems.append("insufficient answer still returned references")

    combined = trace.get("combined") or {}
    if case.verdict and combined.get("verdict") != case.verdict:
        problems.append(f"verdict {combined.get('verdict')!r} != {case.verdict!r}")
    if case.category and combined.get("category") != case.category:
        problems.append(f"category {combined.get('category')!r} != {case.category!r}")
    if case.band:
        score = combined.get("score") or {}
        if score.get("band") != case.band:
            problems.append(f"score band {score.get('band')!r} != {case.band!r}")
    if case.failed_contains:
        failed = _norm(" | ".join(combined.get("failed") or []))
        for fragment in case.failed_contains:
            if _norm(fragment) not in failed:
                problems.append(f"failed conditions do not mention {fragment!r}")

    for fragment in case.answer_contains:
        if _norm(fragment) not in answer:
            problems.append(f"answer does not contain {fragment!r}")
    for fragment in case.answer_forbidden:
        if _norm(fragment) in answer:
            problems.append(f"answer contains forbidden {fragment!r}")

    return problems


def _ask_with_backoff(client, payload: dict):
    """Groq's free tier is token-per-minute limited; wait and retry on 429/503."""
    response = None
    for attempt in range(4):
        if attempt:
            wait = 20.0 * attempt
            print(f"       rate limited — waiting {wait:.0f}s before retry", flush=True)
            time.sleep(wait)
        response = client.post("/api/ask", json=payload)
        if response.status_code not in (429, 503):
            return response
    return response


def main() -> int:
    token_map = tokens()
    failures = 0
    delay = float(os.environ.get("EVAL_DELAY_SECONDS", "12"))

    with TestClient(app) as client:
        for index, case in enumerate(CASES):
            if index and delay > 0:
                time.sleep(delay)
            response = _ask_with_backoff(
                client,
                {"token": token_map[case.org], "question": case.question},
            )
            try:
                body = response.json()
            except ValueError:
                body = {}

            if response.status_code != 200:
                problems = [f"HTTP {response.status_code}: {body}"]
            else:
                problems = check(case, body)

            meta = body.get("meta") or {}
            label = f"Q{case.number:02d} {case.org}"
            if problems:
                failures += 1
                print(f"FAIL {label}  ({meta.get('total_ms', '?')} ms)")
                for problem in problems:
                    print(f"       - {problem}")
            else:
                verdict = (body.get("decision_trace") or {}).get("combined", {}).get("verdict")
                suffix = f" · {verdict}" if verdict else ""
                print(
                    f"PASS {label}  {body.get('status')}{suffix} "
                    f"· {len(body.get('references') or [])} refs · {meta.get('total_ms', '?')} ms"
                )

        # Error paths.
        error_cases = [
            (
                "empty question",
                {"token": token_map["NU"], "question": ""},
                400,
                "EMPTY_QUESTION",
            ),
            (
                "bad token",
                {"token": "x" * 40, "question": "hello"},
                401,
                "INVALID_TOKEN",
            ),
            (
                "long question",
                {"token": token_map["NU"], "question": "a" * 501},
                400,
                "QUESTION_TOO_LONG",
            ),
        ]
        for name, payload, expected_status, expected_code in error_cases:
            response = client.post("/api/ask", json=payload)
            body = response.json() if response.content else {}
            code = (body.get("error") or {}).get("code")
            if response.status_code == expected_status and code == expected_code:
                print(f"PASS error/{name}  {response.status_code} {code}")
            else:
                failures += 1
                print(
                    f"FAIL error/{name}  expected {expected_status} {expected_code}, "
                    f"got {response.status_code} {code}"
                )

    total = len(CASES) + 3
    print(f"\n{total - failures}/{total} checks passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
