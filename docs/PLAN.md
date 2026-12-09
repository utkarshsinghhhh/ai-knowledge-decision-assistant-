# Build plan

Status: **docs phase complete** → implementation next.

---

## 1. File tree (target)

```
Demo_project/
├─ app/
│  ├─ main.py                  # app factory, startup (schema, WAL), router mounts
│  ├─ config.py                # pydantic-settings from .env
│  ├─ db.py                    # connection helper, tenant-scoped query helpers
│  ├─ schema.sql               # DDL (docs/DATABASE.md)
│  ├─ errors.py                # AppError + exception handler → {error:{code,message}}
│  ├─ security.py              # bcrypt, sessions, token gen/hash/encrypt, Fernet
│  ├─ deps.py                  # get_current_org(), resolve_token_org()
│  ├─ models.py                # pydantic request/response models
│  ├─ routers/
│  │  ├─ auth.py               # register/login/logout/me
│  │  ├─ documents.py          # list/upload/delete
│  │  ├─ assistant_admin.py    # get URL, regenerate, snippets
│  │  ├─ ask.py                # ORCHESTRATOR + rate limit
│  │  ├─ usage.py              # summary
│  │  └─ pages.py              # landing/login/dashboard/embed HTML
│  ├─ ingestion/
│  │  ├─ pdf.py                # magic bytes, limits, pypdf page extraction
│  │  ├─ chunker.py            # 800/150 per-page chunks
│  │  └─ indexer.py            # embed batch → chunks + FTS transaction
│  ├─ retrieval/
│  │  ├─ keyword.py            # FTS5/bm25
│  │  ├─ vector.py             # numpy cosine + per-org cache
│  │  ├─ fuse.py               # RRF
│  │  └─ service.py            # search(org_id, query) → context[] + top_score
│  ├─ ai/
│  │  ├─ groq_client.py        # httpx, retry/backoff, JSON repair, timeouts
│  │  ├─ prompts.py            # decompose + answer + repair prompts
│  │  ├─ decompose.py          # LLM #1 → intent/slots/decision keys + validation
│  │  └─ generate.py           # LLM #2 → answer + citations + validation
│  ├─ decisions/
│  │  ├─ types.py              # RuleConfig, Slot, DecisionResult, CombinedVerdict
│  │  ├─ boolean_engine.py
│  │  ├─ choice_engine.py
│  │  ├─ score_engine.py
│  │  ├─ classifier.py         # rule-based intent classifier (fallback)
│  │  ├─ combiner.py           # AND/gate/verdict + explanation
│  │  └─ rules_seed.py         # NU + CIT rule definitions
│  ├─ templates/
│  │  ├─ base.html  landing.html  auth.html
│  │  ├─ dashboard/{overview,knowledge,assistant,usage}.html
│  │  └─ embed.html
│  └─ static/
│     ├─ css/app.css           # design system (no Tailwind CDN, works offline)
│     ├─ js/app.js             # toasts, copy, upload progress, delete confirm
│     ├─ js/chat.js            # widget chat, streaming-less fetch, source chips, trace
│     └─ embed.js              # bubble launcher → iframe
├─ scripts/
│  ├─ seed.py                  # schema + 2 orgs + PDFs + chunks + rules
│  ├─ make_sample_pdfs.py      # reportlab generators (committed output in sample_data/)
│  ├─ reset.py                 # wipe data/ for a clean demo
│  └─ eval_questions.py        # runs the 16-question suite, prints a pass/fail table
├─ sample_data/
│  ├─ northfield/*.pdf (3)     crescent/*.pdf (3)
│  ├─ questions.json           # 16 questions + expected status/reference
│  └─ README.md
├─ tests/
│  ├─ conftest.py              # temp DB, two-org fixture, fake LLM
│  ├─ test_limits.py
│  ├─ test_isolation.py
│  ├─ test_decisions.py
│  ├─ test_tokens.py
│  └─ test_ask_matrix.py       # @integration when GROQ_API_KEY present
├─ demo/embed-demo.html        # "external" page proving the embed
├─ docs/                       # ARCHITECTURE, API, DATABASE, TEST_DATA, PLAN
├─ requirements.txt  requirements-dev.txt  .env.example  .gitignore  README.md
```

---

## 2. Implementation order

### Day 1 — foundation + ingestion (≈6–8 h)

1. `config.py`, `db.py`, `schema.sql`, `main.py` skeleton, error envelope.
2. Auth: register/login/logout/me, bcrypt, session cookie, dashboard shell.
3. `/api/documents` GET + POST: magic bytes → size → pypdf → page limit → text check → chunk → embed → transaction. Meaningful error codes for every limit.
4. Delete + doc table UI + upload dropzone with progress.
5. `tests/test_limits.py` green.

**Gate:** 3 PDFs uploaded per org, limits produce the documented errors, chunks + FTS rows exist.

### Day 2 — AI pipeline (≈8 h)

6. Retrieval: FTS5 BM25 + vector cache + RRF + `search()` with mandatory `org_id`; unit-test isolation of both legs.
7. Groq client (retry/backoff, JSON repair) + `decompose` + `generate` + prompts.
8. Decision engines + `combiner` + rule seeding for both orgs; `tests/test_decisions.py` truth tables.
9. `/api/ask` orchestrator: token → retrieval → gate → decompose → parallel `gather` → combine → generate → citation validation → usage row.
10. Embed page + `embed.js` + decision-trace panel + `demo/embed-demo.html`.
11. Assistant tab (URL, regenerate, snippets) + usage counters.
12. `tests/test_isolation.py`, `test_tokens.py` green.

**Gate:** the 16-question suite behaves as in `docs/TEST_DATA.md`; multi-condition question shows 4+ parallel decisions.

### Day 3 — demo, docs, polish (≈5–6 h)

13. `scripts/make_sample_pdfs.py` → realistic 3–6 page PDFs; commit output.
14. `scripts/eval_questions.py` → matrix output for the video.
15. UI polish pass (empty states, skeletons, toasts, mobile), landing page.
16. README/docs final accuracy pass, `.env.example`, screenshots.
17. Optional deploy (Render/Railway, persistent disk).
18. Record the demo video, then a final clean-clone smoke test (`git clone` → quickstart → works).

---

## 3. Frontend design brief

No framework build step; one hand-written CSS file + Alpine.js. Goal: looks like a funded SaaS, not a bootcamp CRUD.

**Tokens**

| Token | Value |
|---|---|
| Font | Inter (system fallback `-apple-system, Segoe UI`) |
| Ink | `#0F172A` · muted `#64748B` · line `#E2E8F0` |
| Surface | `#FFFFFF` cards on `#F6F7FB` canvas |
| Accent | `#4F46E5` → `#7C3AED` gradient |
| Semantic | success `#059669` · warn `#D97706` · danger `#E11D48` |
| Radius / shadow | 16px cards, 10px inputs, `0 1px 2px rgba(15,23,42,.06), 0 8px 24px -12px rgba(15,23,42,.18)` |

**Layout** — fixed 248px sidebar (org name + avatar initial, nav: Overview, Knowledge Base, Assistant, Usage, Logout), content max-width 1080px, 32px gutters.

**Key components**

- **Overview cards** — Documents `3 / 10` with a thin progress bar, Questions, Answered, Needs review. Whisper-quiet borders, big numerals.
- **Upload dropzone** — dashed 1.5px border, drag-active state, per-file progress row, then toast (success/error with the exact error code).
- **Document table** — filename with PDF glyph, pages, size, status pill (`Ready` emerald / `Failed` rose), delete with confirm popover.
- **Assistant tab** — token masked with reveal, copy URL, copy iframe snippet, copy `<script>` snippet (dark code blocks with copy affordance), regenerate with a "old link stops working" warning, live preview iframe on the right.
- **Usage** — 4 counters, avg latency, recent questions table with status pill and reference count.
- **Widget** — floating bubble (bottom-right, 380×560 panel, 20px radius, subtle shadow), header with org name + "Powered by AskDocs", user bubble indigo right, assistant bubble white left, source chips `Scholarship_Rules.pdf · p.4`, typing dots, and a collapsible **"How this was decided"** panel with ✅/❌ chips per boolean, a Choice chip, and a Score meter (0–100 + band). *This is the visible proof of LLM + System 1 working together.*

**Accessibility / details** — focus rings on every control, `aria-live="polite"` on the transcript, 44px touch targets in the widget, `prefers-reduced-motion` respected, no layout shift on load.

---

## 4. Demo video script (≈14 min)

| Time | Segment |
|---|---|
| 0:00–0:50 | Problem: orgs need a grounded assistant, not a chatbot; what we built (30s of the landing page) |
| 0:50–2:20 | Register a third org live → dashboard tour (limits, counters) |
| 2:20–3:40 | Upload 2 PDFs → show chunk/page counts → trigger 3 limit errors (11th doc, 30 pages, fake PDF) |
| 3:40–5:00 | Assistant tab: URL, regenerate (old link 401), copy iframe + script snippet → paste into `demo/embed-demo.html` → chat from the "external" site |
| 5:00–6:20 | Direct + procedural + comparison questions with references |
| 6:20–9:00 | **The multi-condition question**: decompose JSON on screen → parallel boolean/choice/score → combiner verdict → answer → expand "How this was decided" |
| 9:00–10:00 | No-answer question + invalid token + rate limit / degradation behaviour |
| 10:00–11:30 | **Isolation**: NU vs CIT, same question → different verdict; cross-tenant probe → "not in knowledge base"; run `pytest -q` isolation suite |
| 11:30–13:30 | Architecture walkthrough: diagram, retrieval, rule table, code (`ask.py` + `boolean_engine.py` + `combiner.py`), security model |
| 13:30–14:30 | Limitations + production roadmap + close |

Narration rule from the brief: explain **architecture and data flow**, never chain-of-thought — show the *decision trace* object (inputs → rule → verdict), not model reasoning.

---

## 5. Risk register

| Risk | Mitigation |
|---|---|
| `model2vec` first-run download (~30 MB) fails / slow | fetched once from Hugging Face and cached locally (`.cache/`, git-ignored); retry is safe and `scripts/seed.py` can be re-run |
| Groq 429 / TPM limits | 2 calls/question max, exponential backoff, `openai/gpt-oss-20b` fallback, graceful degraded answer |
| LLM returns non-JSON | `response_format=json_object` + one repair call + rule-based classifier fallback |
| SQLite "database is locked" | WAL + single worker + `busy_timeout`; documented production move to Postgres |
| Scanned PDFs (no text) | detect empty extraction → `NO_EXTRACTABLE_TEXT` with guidance |
| Demo day network failure | degraded extractive answer path + seeded DB so retrieval still works offline |
| Scope creep | rule extraction from arbitrary PDFs is explicitly out of scope (production roadmap #1) |

---

## 6. Definition of done

- [ ] Registration → login → upload → assistant URL → embed → question → answer with cite, all in one session
- [ ] All limits produce the documented codes with human messages
- [ ] ≥ 2 decision types used in one answer (boolean + choice + score)
- [ ] Independent decisions execute concurrently (`asyncio.gather`) and failures are isolated
- [ ] 16-question suite behaves per `docs/TEST_DATA.md`
- [ ] Isolation suite green: cross-tenant retrieval, token→admin, cookie→ask, regenerate, tenant delete
- [ ] No secrets in repo; `.env.example` complete
- [ ] README quickstart verified on a clean clone
- [ ] Video recorded (8–15 min) with product + architecture + decision flow + isolation
