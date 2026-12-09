# Demo video script (target: 10–12 minutes)

A screen recording with voice-over is enough. Record at 1080p, keep the terminal and browser at a readable
zoom, and have the app already seeded (`python -m scripts.seed`) before recording.

Before you hit record:

```powershell
.venv\Scripts\activate
uvicorn app.main:app --port 8000
```

Open tabs in this order: landing page, dashboard, knowledge base, assistant, usage, `/demo/embed-demo.html`,
`docs/ARCHITECTURE.md` (for the diagram), and `app/routers/ask.py` (for the code walkthrough).
Have both demo credentials at hand:

| Org | Email | Password |
|---|---|---|
| Northfield University | `admin@northfield.edu` | `Demo1234!` |
| Crescent Institute of Technology | `admin@crescent.ac.in` | `Demo1234!` |

---

## 0:00 — 0:40 · What this is

> "This is a multi-tenant AI knowledge assistant. Each organization uploads its own PDFs, gets its own
> assistant URL, and embeds that assistant on any external page. Visitors ask questions and get answers
> grounded in that organization's documents — with page references. The key idea is that an LLM handles
> language, while deterministic decision models handle the parts that must be exact: eligibility checks,
> category choice and policy support scores."

Show the landing page, then the two-org dashboard.

---

## 0:40 — 2:00 · Product walkthrough: accounts and knowledge base

1. `/register` — create an organization (name, email, password). Show the dashboard landing on overview.
2. **Knowledge Base** tab:
   - show the limits card: **10 PDFs / 20 pages / 10 MB**;
   - upload one PDF from `sample_data/northfield/` that is not yet in the base (or delete one first, then
     re-upload it) so the ingest, page count and chunk count are visible;
   - show a rejected upload — drag any non-PDF file → `NOT_A_PDF`; upload the same PDF twice →
     `DUPLICATE_DOCUMENT`;
   - delete a document and note the list updates.
3. **Usage** tab — questions asked / answered / unable-to-answer, latency and recent activity.

---

## 2:00 — 3:00 · Assistant URL and embed code

1. **Assistant** tab → copy the assistant URL, note the token is a 32-byte unguessable value and that the
   database stores only a hash + encrypted copy.
2. Show the embed snippet:

   ```html
   <script src="http://localhost:8000/static/js/embed.js" data-token="…" data-base="http://localhost:8000" defer></script>
   ```

3. Open `/demo/embed-demo.html` — a mock third-party student portal — and paste the token (or use
   `?token=…`). The chat bubble in the corner is the embedded assistant. Ask one simple question here so
   the "works without login" point is explicit.
4. Back in the dashboard, click **Regenerate token** and show that the old URL stops working
   (`This assistant link is invalid or has been regenerated.`).

---

## 3:00 — 5:00 · Question coverage

In the embedded widget, ask these in order (the answers come with `file.pdf — Page N` chips):

| # | Question | What to point out |
|---|---|---|
| 1 | "What is the minimum CGPA required for the merit scholarship?" | direct fact, cited page |
| 2 | "What happens if I fail two subjects in one semester?" | policy |
| 3 | "How do I apply for a room change mid-semester?" | procedure |
| 4 | "Merit scholarship vs sports top-up — which pays more?" | comparison |
| 5 | "What is the deadline for the 2027 exchange program to Japan?" | **refusal**: "I couldn't find that … so I won't guess" |

> "Number 5 is the anti-hallucination gate: retrieval finds no usable evidence, so we never call the LLM
> for an answer at all — we refuse and list what the knowledge base does cover."

---

## 5:00 — 7:30 · The multi-condition decision (the core demo)

Ask the Northfield assistant:

> "I'm a 3rd year CSE student with CGPA 8.4, 82% attendance, and I already hold a sports top-up. Am I
> eligible for the merit scholarship?"

While it answers, explain the pipeline:

1. **Retrieval** — FTS5 (BM25) + local static embeddings fused with Reciprocal Rank Fusion, all filtered
   by `org_id`.
2. **LLM #1 (understand / decompose)** — returns intent, slots (year, CGPA, attendance, existing
   scholarships) and *which rule keys* apply.
3. **System 1 engines, run in parallel** (`asyncio.gather`):
   - **boolean** — `CGPA >= 8.0`, `year >= 2`, `attendance >= 75`, no full scholarship, aid cap ≤ 50%;
   - **choice** — which policy category fits (merit / sports top-up / need-based / emergency);
   - **score** — weighted 0–100 policy support with a strong / moderate / weak band;
   - **classification** — intent is also derived by a deterministic classifier and cross-checked against
     the LLM label.
4. **Combiner (application logic, no LLM)** — merges the verdicts into one result
   (`eligible` / `partially_eligible` / `not_eligible`, category, failed conditions, score band).
5. **LLM #2 (generate)** — turns context + verdicts into prose, restricted to retrieved sources; every
   number in the answer is checked against the retrieved text and the decision output, with one repair
   retry before falling back to an extractive answer.

Show the decision trace JSON (`POST /api/ask` response) so the separate steps are visible.

Then ask the negative variant:

> "I'm in 1st year with CGPA 8.9 and 90% attendance. Can I get the merit scholarship?"

→ `not_eligible`, failed condition "Second year". Point out that the LLM did **not** decide this — the
boolean engine did, and the LLM only explained it.

---

## 7:30 — 9:00 · Multi-tenant isolation

1. Ask the **same** question to both assistants ("What time is hostel curfew?").
   - Northfield answers **22:30** from its Hostel Allocation Policy.
   - Crescent says the knowledge base doesn't contain it — because its PDFs are different.
2. Ask the scholarship question to the Crescent assistant and show the **different verdict**, because
   Crescent's seeded rules require final year, CGPA ≥ 8.5, income limits and no other scholarship.
3. Show the tests:

   ```powershell
   pytest -q                      # 60 tests
   python -m scripts.eval_questions   # 16-question acceptance suite
   ```

   Mention `tests/test_isolation.py` proves retrieval, document lists, usage and tokens are scoped by
   `org_id`, and that an assistant token gets 401 on every admin endpoint.

---

## 9:00 — 10:30 · Architecture recap

Show `docs/ARCHITECTURE.md` (mermaid diagram) and the code in `app/routers/ask.py`:

- **Frontend** — Jinja2 + Alpine.js, no build step; iframe widget + `embed.js` bubble.
- **API** — FastAPI; admin routes use an httpOnly session cookie, the public route is `POST /api/ask`.
- **Tenant resolution** — token → SHA-256 lookup → organization; every SQL query is filtered by `org_id`.
- **Knowledge base** — pypdf → per-page chunking (~800 chars, 150 overlap) → FTS5 + embeddings stored in
  SQLite.
- **AI layer** — LLM for understanding and language; System 1 engines (boolean / choice / score) for
  decisions; combiner for application logic; second LLM for the answer.
- **Why this split** — eligibility is arithmetic and policy, not language: it must be reproducible,
  testable and explainable. The LLM is used where it is genuinely better — parsing messy natural language
  and writing the final explanation.

Close on the trade-offs: seeded `policy_rules` for the demo (auto-extraction is the top production item),
SQLite/FTS5 for zero-infrastructure review, graceful extractive mode when the LLM is unavailable.

---

## 10:30 — 11:00 · Wrap-up

> "Registration → upload → assistant URL → embed → visitor question → retrieval → LLM decomposition →
> parallel decision models → combined verdict → grounded answer with page references. Two organizations,
> two isolated knowledge bases, two different decision outcomes from the same question."

Mention how to run it (README quickstart, `.env.example`, `python -m scripts.seed`) and where the limits
and error catalogue live (`app/errors.py`).
