# Architecture

> The design goal of this assignment is *not* "PDF + one big prompt". It is a system where the **LLM does language work**, **System‑1 engines do structured decisions**, and **application code** orchestrates and combines them.

## 1. Component map

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ Browser                                                                     │
│   Admin dashboard (Jinja2 + Alpine)          Visitor widget (iframe/embed.js)│
└───────────────┬──────────────────────────────────────┬──────────────────────┘
                │ session cookie                       │ assistant token only
┌───────────────▼──────────────────────────────────────▼──────────────────────┐
│ FastAPI                                                                     │
│                                                                             │
│  routers/auth        → bcrypt, sessions table, httponly cookie              │
│  routers/documents   → limit checks, pypdf extract, chunk, embed, index     │
│  routers/ask         → ORCHESTRATOR (the pipeline below)                    │
│  routers/pages       → dashboard + /embed/{token}                           │
│                                                                             │
│  retrieval/  keyword.py (FTS5 bm25)   vector.py (numpy cosine)              │
│              fuse.py (RRF)            service.py (org-scoped API)           │
│                                                                             │
│  ai/         groq_client.py (retry/backoff, JSON repair)                    │
│              decompose.py   → LLM #1 (classify + slots + decision requests) │
│              generate.py    → LLM #2 (grounded answer + citations)          │
│                                                                             │
│  decisions/  boolean_engine.py  choice_engine.py  score_engine.py           │
│              classifier.py      combiner.py       rules_seed.py             │
└───────────────┬─────────────────────────────────────────────────────────────┘
                │
┌───────────────▼─────────────────────────────────────────────────────────────┐
│ SQLite (WAL)                                                                │
│  organizations · sessions · documents · chunks · chunks_fts(FTS5)           │
│  policy_rules · questions                                                   │
│  + uploaded PDFs on disk under data/uploads/{org_id}/                       │
└─────────────────────────────────────────────────────────────────────────────┘
```

## 2. Multi-tenancy model

Isolation is **not** a UI concern; it is a data-access invariant.

| Layer | Control |
|---|---|
| Identity | Admin request → session table → `org_id`. Assistant request → token hash → `org_id`. No other way to obtain an org. |
| Dependency injection | `get_current_org()` / `resolve_token_org()` return an `OrgContext`; handlers cannot see a "current org" from anywhere else. |
| Data access | Every query includes `WHERE org_id = ?`. `retrieval.search(org_id=..., ...)` has **no default** for `org_id` — omitting it is a `TypeError`, not a leak. |
| Filesystem | `data/uploads/{org_id}/{document_id}.pdf`; the route that serves previews re-checks ownership before streaming. |
| Defense in depth | `tests/test_isolation.py` asserts cross-tenant reads return zero chunks even when the same words exist in both knowledge bases. |

`org_id` is a UUID4 hex string, never derived from the token or provided by the client.

## 3. Ingestion pipeline

```
upload → magic-byte check (%PDF) → size ≤ 10 MB
       → parse with pypdf → encrypted? reject
       → page_count ≤ 20 → text-extractability check (min ~40 words total)
       → per-page text → chunker (≈800 chars, 150 overlap, page preserved)
       → model2vec batch → float32[256] normalized → BLOB
       → transaction: documents + chunks + chunks_fts
```

Why per-page chunking: a chunk belongs to exactly one page, so a citation is always exact (`Scholarship_Rules.pdf — Page 4`). No "page 3–5" ambiguity, no offset math.

Doc-count limit is checked inside the same transaction as insert (with a unique index on `(org_id, sha256)` to stop accidental duplicates).

Failures roll back cleanly: a failed ingest leaves a `documents` row with `status='failed'` and an `error` message shown in the dashboard, and **no** orphan chunks.

## 4. Retrieval

**Hybrid, fused with Reciprocal Rank Fusion.**

1. **Keyword** — FTS5 over chunk text, `bm25()` ranking, query sanitized into quoted OR-terms. Catches exact policy names, codes, numbers ("CGPA 8.0", "Section 4.2").
2. **Dense** — cosine over l2-normalized embeddings (`minishlab/potion-base-8M`, 256-dim, NumPy CPU). Catches paraphrase ("marks requirement" ≈ "CGPA").
3. **Fusion** — `score = Σ 1/(60 + rank_i)` per chunk across both lists → top `RETRIEVAL_TOP_K` (default 8).
4. **Guard** — if the best dense cosine similarity is `< INSUFFICIENT_THRESHOLD` (default 0.32) **and** FTS returned no hits, the request short-circuits to the "not in knowledge base" response *without* an LLM call. This is a deterministic anti-hallucination gate.

Vectors live in-process: `dict[org_id] → np.ndarray[n, 384]` with an LRU cache invalidated by a per-org `chunks_version` counter bumped on ingest/delete. At the assignment's maximum (3 orgs × 10 docs × 20 pages ≈ 1–2k chunks) similarity is a single `matmul`.

## 5. The ask pipeline (core of the assignment)

```
POST /api/ask {token, question}
 1. validate token → org_id                      (server-side only)
 2. validate question: 3..500 chars, rate limit
 3. hybrid retrieval (org-scoped)                → context[8], top_score
 4. deterministic guard: no evidence?            → status=insufficient (no LLM)
 5. LLM #1  decompose                            → intent + slots + decision requests
 6. System 1 execute decisions in PARALLEL       → boolean / choice / score verdicts
 7. application logic combines verdicts          → verdict + failures + explanation
 8. LLM #2  generate answer from context         → answer + used_sources
 9. validate citations ⊆ retrieved chunks        → drop/repair hallucinated refs
10. persist usage + return answer, references, trace
```

### 5.1 Step 5 — LLM as *understanding*, not as *judge*

LLM #1 receives the question, the retrieved excerpts, and the **list of `rule_key`s that exist for this org**. It must return:

```json
{
  "intent": "multi_condition_decision",
  "language": "en",
  "slots": { "gpa": 8.4, "year": 3, "attendance_pct": null, "existing_scholarships": ["sports"], "program": "CSE" },
  "decisions": ["merit_gpa_min", "merit_year_min", "merit_attendance_min", "merit_no_other_scholarship", "scholarship_category", "merit_support_score"],
  "missing_slots": ["attendance_pct"]
}
```

Hard rules enforced in code (not in the prompt):

- Unknown `rule_key`s are **dropped** and logged — the LLM cannot invent policy.
- `slots` are validated by type/range; invalid values become `missing_slots`.
- If JSON is malformed → one repair attempt → fall back to the rule-based classifier and **no** decisions (`degraded: true`).

The LLM therefore never says "eligible" or "not eligible". It only says *what to evaluate* and *with which inputs*.

### 5.2 Step 6 — System‑1 engines (deterministic, parallel)

| Type | Engine | Semantics | Example rule |
|---|---|---|---|
| **Boolean** | `boolean_engine` | `field op value` with ops `>= > <= < == != in not_in` | `gpa >= 8.0`, `attendance_pct >= 75`, `existing_scholarships not_in ["merit"]` |
| **Choice** | `choice_engine` | ordered option list, first matching predicate wins; returns option + priority + reason | `["merit","sports_topup","need_based","emergency"]` |
| **Score** | `score_engine` | weighted sum of normalized factors → `0..100` + band `strong/moderate/weak` | `0.5·gpa + 0.2·attendance + 0.2·extracurricular + 0.1·need` |
| **Classification** | `classifier` | keyword/pattern rules → intent; used as cross-check and LLM fallback | "how do I…" → `procedure` |

Each engine is a pure function `(rule_config, slots) → DecisionResult` with `passed/value/score/explanation/source`. Pure functions = unit-testable truth tables, no I/O, no model calls.

Execution: `asyncio.gather(*(asyncio.to_thread(run, rule, slots) for rule in rules))`. Independent rules run concurrently; a crashed rule yields `error` for that rule only, never a 500 for the whole request.

**Parallelism is honest here**: the engines are fast CPU work, so the concurrency is structural (independent decisions, isolated failure) and keeps the CPU-bound embed/similarity work off the event loop. The README does not pretend it is a latency win.

### 5.3 Step 7 — combination (application logic, no LLM)

`combiner.py` implements explicit policy semantics:

```
mandatory = [r for r in results if r.kind == "boolean" and r.mandatory]
eligible  = all(r.passed for r in mandatory) and score.band != "weak"
category  = choice.result
verdict   = "eligible" | "not_eligible" | "partially_eligible" (missing slots)
```

It returns a machine-readable verdict **and** a human explanation of which conditions failed, e.g.:

```json
{
  "verdict": "not_eligible",
  "category": "need_based",
  "failed": ["merit_attendance_min"],
  "score": { "value": 61, "band": "moderate" },
  "missing": []
}
```

### 5.4 Step 8 — LLM as *writer*, grounded

LLM #2 gets the verdict, the failed conditions, and only the retrieved chunks (each labelled `[S1] … [S8]` with file+page). It must return:

```json
{ "answer": "...", "used_sources": ["S2","S5"], "insufficient": false }
```

Post-validation in code:

1. `used_sources ⊆ provided labels` — otherwise the citation is discarded.
2. `insufficient: true` or zero valid citations → `status = insufficient`, canned honest message.
3. Answer text must not exceed the context's support: if the model wrote a policy number that appears in **no** chunk, it is flagged and the answer is regenerated once without it (last-resort: extractive answer).

This is the difference between "RAG" and being *grounded*: a deterministic verifier sits between the model and the user.

### 5.5 Graceful degradation

| Failure | Behaviour |
|---|---|
| Groq timeout / 429 | retry ×2 with exponential backoff; then `degraded` |
| LLM #1 down | rule-based classifier, skip decisions, answer from context only |
| LLM #2 down | extractive answer (top sentences of top chunks) + references, `degraded: true` |
| Decision engine error | that rule marked `error`; combiner returns `partially_eligible` and names the failed rule |
| Nothing retrieved | `insufficient` with a helpful message, logged for the usage dashboard |

## 6. Data flow — embedding & the widget

```mermaid
sequenceDiagram
  participant P as External page
  participant W as embed.js
  participant E as /embed/{token}
  participant A as /api/ask
  P->>W: <script src="/static/js/embed.js" data-token="...">
  W->>W: inject launcher bubble
  W->>E: iframe src=/embed/{token}
  E->>E: resolve token → org branding
  E->>A: POST {token, question}
  A-->>E: {answer, references[]}
  E-->>P: rendered chat bubbles + source chips
```

The widget is a separate document, so its CSS cannot be polluted by the host page, and the host page cannot read the widget's cookies (no cookies involved at all — token only, posted in the body, no `Access-Control-Allow-Credentials`).

## 7. Security model

**Threats considered**

| Threat | Mitigation |
|---|---|
| Tenant B asks a question answered by Tenant A's PDF | retrieval filters by `org_id`; isolation test asserts disjoint results |
| Guessing another org's token | 32 bytes from `secrets.token_urlsafe` (~256 bits); lookup by SHA-256; no enumeration endpoint |
| Token stolen from the page | only grants *ask* rights on that org's public assistant; cannot read admin APIs, cannot list/delete documents, cannot download PDFs |
| Admin session hijack | httpOnly + SameSite=Lax, `Secure` in prod, 7-day expiry, rotation on login, SHA-256 stored server-side |
| SQL injection | parameterized queries everywhere (including FTS, which uses bound parameters) |
| XSS via PDF content | Jinja2 autoescaping; chat renders answers with `textContent`/escaped markdown-lite, never `innerHTML` from model output |
| Malicious upload | magic bytes, size, page count, pypdf parse, encrypted reject, disk path derived from `document_id` (never the filename) |
| Token leakage in logs | tokens are masked to prefix+`…` in logs; body logging disabled for `/api/ask` |
| Cost abuse of `/api/ask` | per-token sliding-window rate limit (30/min), 500-char cap, no-LLM fast path when retrieval is empty |

**What is deliberately out of scope** (per brief "enterprise-grade auth not required"): SSO, MFA, email verification, password reset, per-seat RBAC.

## 8. Design decisions & trade-offs

| Decision | Alternative | Why this |
|---|---|---|
| SQLite + FTS5 + numpy | Postgres + pgvector | reviewer runs one command; zero infra; the brief caps scale at 20 pages × 10 docs |
| Local static embeddings | OpenAI/Groq embeddings | Groq has no embeddings API; local keeps retrieval free and offline, and forces the LLM to do *only* language work |
| Rules in a DB table | Rules hard-coded in Python | same engine serves multiple orgs with different policies → proves multi-tenancy at the *decision* level too |
| LLM picks rules, engine evaluates | LLM evaluates from prompt | the brief's core ask; also auditable, testable, reproducible |
| Server-rendered Jinja + Alpine | React/Vite SPA | no build step, single process, less time on plumbing, more on AI architecture |
| 2 LLM calls/question | 1 mega-prompt | the mega-prompt is exactly what the brief penalizes; 2 calls also protects the free-tier rate limit |
| Per-page chunks | per-document chunks | exact citations, which the brief explicitly asks for |
| Deterministic citation verifier | trust the model | grounding requirement #9 |

## 9. Requirement → implementation map

| Brief § | Where |
|---|---|
| 1 multi-tenant | `org_id` everywhere; `docs/ARCHITECTURE.md#2`; `tests/test_isolation.py` |
| 2 account | `app/routers/auth.py`, `app/security.py` |
| 3 KB + limits | `app/ingestion/pdf.py`, `app/routers/documents.py` |
| 3 assistant URL | `app/routers/assistant_admin.py` |
| 3 embed | `app/static/js/embed.js`, `app/templates/embed.html`, `demo/embed-demo.html` |
| 4 visitor UX | `app/templates/embed.html` |
| 5 pipeline | `app/routers/ask.py` |
| 6 LLM + System 1 | `app/ai/`, `app/decisions/` |
| 7 decision types | boolean, choice, score, classification |
| 8 no single prompt | rules selected by LLM, evaluated by code, combined by code, written by LLM |
| 9 grounded | retrieval gate + citation validator + `insufficient` path |
| 10 coverage | `docs/TEST_DATA.md` |
| 11 API + security | `docs/API.md`, `docs/ARCHITECTURE.md#7` |
| 12 dashboard | `app/templates/dashboard/*` |
| 13 errors | `docs/API.md#error-catalogue`, `app/errors.py` |
| 14 stack | README |
| 17 README | README + `docs/` |
| 18 test data | `scripts/seed.py`, `sample_data/` |
