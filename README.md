# AskDocs — Multi-Tenant AI Knowledge & Decision Assistant

Turn an organization's PDFs into a grounded, embeddable assistant — with **LLMs for language** and **System‑1 decision models for structured reasoning**.

> **Status:** implemented and runnable end-to-end — `python -m scripts.seed` followed by `uvicorn app.main:app` gives the full demo (2 orgs, 6 PDFs, 16-question test matrix).
> See [`docs/PLAN.md`](docs/PLAN.md) for the build order and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the deep dive.

---

## What it does

| Requirement | How this repo satisfies it |
|---|---|
| Multi-tenant SaaS | Every row is scoped by `org_id`; retrieval *cannot* be called without an org context |
| Org accounts | Register / login / logout, bcrypt + httpOnly session cookie |
| Knowledge base | PDF upload with hard limits (**10 docs / 20 pages / 10 MB**), list, delete |
| Assistant URL | Unguessable 32‑byte token per org, regenerable, works without login |
| Embeddable | `/embed/{token}` iframe + `embed.js` bubble launcher + `demo/embed-demo.html` |
| Hybrid retrieval | SQLite **FTS5 (BM25)** + **local static embeddings** (model2vec) fused with RRF |
| LLM + System 1 | LLM classifies/decomposes; deterministic **boolean / choice / score / classification** engines decide; app logic combines |
| Parallel decisions | Independent rules executed concurrently via `asyncio.gather` |
| Grounded answers | Answers constrained to retrieved chunks, returned with `file.pdf — Page N` references |
| No-answer honesty | Low-retrieval fast path *and* citation validation → "knowledge base does not contain this" |
| Isolation proof | `tests/test_isolation.py` + documented manual cross-tenant demo |
| Usage | questions asked / answered / insufficient, latency, recent activity |

## Stack

| Layer | Choice | Why |
|---|---|---|
| Backend | Python 3.11, FastAPI, Uvicorn | assignment is stack-agnostic; async fits parallel decisions |
| DB | SQLite (WAL) + FTS5 | zero-infra local run for reviewers; production path = Postgres + pgvector |
| PDF | `pypdf` | page-accurate extraction → page-accurate citations |
| Embeddings | `model2vec` (`minishlab/potion-base-8M`, 256-dim, NumPy/CPU) | Groq has **no** embeddings endpoint; local = free, offline, no vendor lock, no ONNX runtime to install |
| LLM | Groq · `openai/gpt-oss-120b` (JSON mode) | fast, free tier, reliable structured output |
| Decisions | Pure-Python engines + `policy_rules` table | deterministic, unit-testable, explainable |
| Frontend | Jinja2 + hand-written CSS + Alpine.js | no build step, one process, still looks like a real SaaS |
| Tests | pytest | limits, isolation, decision truth tables, question matrix |

## Quickstart

Prerequisites: **Python 3.11+**, internet for the first run (embedding model download, ~30 MB), and a **Groq API key** ([console.groq.com](https://console.groq.com)).

> **No API key?** The app still boots and serves the UI, uploads, retrieval and decisions — the assistant just answers in a deterministic *extractive* mode (it returns the best matching policy passage with citations instead of a written answer) and logs `GROQ_API_KEY missing - the assistant will run in degraded extractive mode`. Everything below works either way.

```bash
# 1. install
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt

# 2. configure
copy .env.example .env      # then paste GROQ_API_KEY=...
# also set APP_SECRET to any 32+ char random string

# 3. seed schema + demo data (2 orgs × 3 PDFs + policy rules)
python -m scripts.seed

# 4. run
uvicorn app.main:app --reload --port 8000
```

Open <http://localhost:8000>.

Demo accounts created by `scripts/seed`:

| Org | Email | Password |
|---|---|---|
| Northfield University | `admin@northfield.edu` | `Demo1234!` |
| Crescent Institute of Technology | `admin@crescent.ac.in` | `Demo1234!` |

Then:

1. Log in → **Knowledge Base** shows 3 PDFs each.
2. **Assistant** tab → copy the assistant URL / embed snippet.
3. Open `/demo/embed-demo.html` — a mock third-party portal — paste the token (or add `?token=…`) to see the widget embedded.
4. Ask the multi-condition scholarship question (see [`docs/TEST_DATA.md`](docs/TEST_DATA.md)).

## Test data

- 2 organizations with **different** scholarship rules on purpose (same question → different verdict).
- 3 PDFs per org (scholarship, hostel/fees, exams/academics).
- 16 questions: direct fact, policy, procedure, comparison, multi-condition, multi-decision, unknown-to-KB, plus 2 isolation probes.
- Full expected-behaviour table: [`docs/TEST_DATA.md`](docs/TEST_DATA.md).

## Question coverage

| Type | Example |
|---|---|
| Direct information | "What is the minimum attendance requirement?" |
| Policy | "What happens if I fail two subjects in one semester?" |
| Procedural | "How do I apply for a hostel room change?" |
| Multi-condition decision | "I'm in 3rd year CSE with CGPA 8.4 and a sports scholarship — am I eligible for a merit scholarship?" |
| Multi-decision | "CGPA 7.9, 2nd year, 68% attendance — which scholarship can I still get?" |
| Comparison | "Merit scholarship vs sports top-up — which pays more?" |
| Not in KB | "What is the deadline for the 2027 exchange program to Japan?" |

## Architecture at a glance

```mermaid
flowchart LR
  subgraph Client
    AD[Admin dashboard]
    WD[Visitor / embedded widget]
  end
  subgraph API["FastAPI"]
    AU[Auth + session]
    UP[Upload & ingest]
    ASK["POST /api/ask"]
  end
  subgraph RAG["Retrieval"]
    FTS[FTS5 · BM25]
    VEC[Vector · potion-8M]
    RRF[RRF fusion]
  end
  subgraph AI["AI layer"]
    L1["LLM #1 · classify + decompose"]
    S1["System 1 engines<br/>boolean · choice · score"]
    CB[Combiner]
    L2["LLM #2 · grounded answer"]
  end
  DB[(SQLite<br/>docs · chunks · rules · usage)]

  AD --> AU --> DB
  AD --> UP --> DB
  WD --> ASK
  ASK --> FTS --> RRF
  ASK --> VEC --> RRF
  RRF --> L1
  L1 --> S1
  S1 --> CB
  CB --> L2 --> WD
  L1 -. Groq .-> L1
  L2 -. Groq .-> L2
  RRF --> DB
  CB --> DB
```

Ask pipeline (parallel decisions):

```mermaid
sequenceDiagram
  participant V as Visitor
  participant A as /api/ask
  participant R as Retrieval
  participant L as LLM #1
  participant E as System 1
  participant C as Combiner
  participant G as LLM #2
  V->>A: token + question
  A->>A: token → org_id (server-side)
  A->>R: hybrid search (org_id filter)
  R-->>A: top chunks + score
  alt score below threshold
    A-->>V: "not in knowledge base" (no LLM call)
  else
    A->>L: question + context + available rule keys
    L-->>A: intent, slots, decisions[]
    par independent decisions
      A->>E: boolean(gpa >= 8.0)
      A->>E: boolean(attendance >= 75)
      A->>E: choice(category)
      A->>E: score(weighted)
    end
    E-->>C: verdicts
    C-->>A: combined result
    A->>G: context + verdicts
    G-->>A: answer + used sources
    A-->>V: answer + references + trace
  end
```

## Security

- **Isolation** enforced at three layers: session/token → `org_id` dependency → every SQL statement filtered by `org_id`. Retrieval helpers require an explicit `org_id` argument.
- **Assistant token**: 32 random bytes; DB stores SHA‑256 (for lookup) + Fernet ciphertext (so the dashboard can re-display the URL). Rotating invalidates the old token immediately.
- **Admin vs assistant separation**: assistant endpoints never read the session cookie; admin endpoints never accept the assistant token.
- **Documents** are stored on disk under a per-org directory and only ever served through authenticated routes — never via a public static path.
- **Uploads** validated by magic bytes, parseability, page count, size *and* text-extractability (scanned PDFs rejected with a clear message).
- Secrets only via env; `.env` is git-ignored.
- See [`docs/API.md`](docs/API.md) for error codes and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#security-model) for the full threat model.

## API (summary)

Admin (session cookie): `POST /api/auth/register|login|logout`, `GET /api/auth/me`, `GET|POST /api/documents`, `DELETE /api/documents/{id}`, `GET /api/assistant`, `POST /api/assistant/regenerate`, `GET /api/usage/summary`.

Public: `POST /api/ask`, `GET /embed/{token}`, `GET /static/js/embed.js`.

Full request/response contracts: [`docs/API.md`](docs/API.md).

## Repository layout

```
app/            FastAPI app, routers, ingestion, retrieval, ai, decisions
app/templates/  Jinja2: landing, auth, dashboard, knowledge, assistant, usage, embed chat
app/static/     CSS design system, Alpine helpers, embed.js
scripts/        seed.py, make_sample_pdfs.py, eval_questions.py
sample_data/    committed demo PDFs (2 orgs × 3); expected outcomes live in
                scripts/eval_questions.py (16 cases) and docs/TEST_DATA.md
tests/          limits, isolation, decisions, ask-matrix
docs/           ARCHITECTURE, API, DATABASE, TEST_DATA, PLAN
```

## Known limitations

- SQLite + in-process vector cache is fine for the assignment's scale (≤10 docs × 20 pages per org); production needs Postgres + pgvector and object storage.
- Rules are seeded per org from the demo PDFs; extracting rules automatically from arbitrary PDFs is out of scope (documented as the #1 production improvement).
- Groq free tier is rate-limited → 2 LLM calls per question, retry + backoff, and graceful degradation to an extractive answer.
- Hybrid retrieval is lexical + dense; cross-encoder reranking would improve comparison questions.
- No email verification / password reset / SSO (explicitly out of scope per the brief).
- Scanned PDFs are rejected rather than OCR'd.

## Production roadmap

1. Auto-extract `policy_rules` from uploaded documents (LLM proposes → human approves → engine executes).
2. Postgres + pgvector, S3 storage, background ingest queue (Celery/Arq).
3. Per-org token rotation audit log, IP/rate limiting, CSP for the embed, signed widget domains.
4. Cross-encoder reranker + answer evaluation harness (groundedness, citation precision).
5. Streaming answers (SSE) and multi-turn conversation memory.

## Docs

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — components, data flow, AI design & rationale
- [`docs/API.md`](docs/API.md) — endpoints, payloads, error catalogue
- [`docs/DATABASE.md`](docs/DATABASE.md) — schema DDL + invariants
- [`docs/TEST_DATA.md`](docs/TEST_DATA.md) — orgs, PDFs, 16 questions, expected results, isolation matrix
- [`docs/PLAN.md`](docs/PLAN.md) — build order, UI brief, demo-video script, requirement→code map
