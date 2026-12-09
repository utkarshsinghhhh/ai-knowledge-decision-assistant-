# Database

SQLite, WAL mode, foreign keys ON, `busy_timeout=5000`. One writer (single uvicorn worker) is sufficient for the assignment's scale. Schema lives in `app/schema.sql` and is applied idempotently at startup (`CREATE TABLE IF NOT EXISTS`).

Production swap: same DDL on Postgres with `vector(384)` instead of `BLOB`, `tsvector` instead of FTS5, and a partial index on `chunks(org_id)`.

---

## ER

```mermaid
erDiagram
  ORGANIZATIONS ||--o{ SESSIONS : has
  ORGANIZATIONS ||--o{ DOCUMENTS : owns
  ORGANIZATIONS ||--o{ CHUNKS : owns
  ORGANIZATIONS ||--o{ POLICY_RULES : defines
  ORGANIZATIONS ||--o{ QUESTIONS : asks
  DOCUMENTS ||--o{ CHUNKS : contains
  DOCUMENTS ||--o{ POLICY_RULES : sources
  CHUNKS ||--|| CHUNKS_FTS : mirrored
```

---

## DDL

```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS organizations (
  id                   TEXT PRIMARY KEY,              -- uuid4 hex
  name                 TEXT NOT NULL,
  email                TEXT NOT NULL COLLATE NOCASE UNIQUE,
  password_hash        TEXT NOT NULL,                 -- bcrypt
  assistant_token_hash TEXT NOT NULL UNIQUE,          -- sha256 hex (lookup)
  assistant_token_enc  TEXT NOT NULL,                 -- Fernet(APP_SECRET) (display)
  assistant_token_prefix TEXT NOT NULL,               -- first 8 chars for masking
  created_at           TEXT NOT NULL                  -- ISO-8601 UTC
);

CREATE TABLE IF NOT EXISTS sessions (
  id         TEXT PRIMARY KEY,                        -- sha256(cookie value)
  org_id     TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_org ON sessions(org_id);

CREATE TABLE IF NOT EXISTS documents (
  id         TEXT PRIMARY KEY,
  org_id     TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  filename   TEXT NOT NULL,                           -- display only, never a path
  size_bytes INTEGER NOT NULL,
  page_count INTEGER NOT NULL,
  sha256     TEXT NOT NULL,
  status     TEXT NOT NULL CHECK (status IN ('ready', 'failed')),
  error      TEXT,
  created_at TEXT NOT NULL,
  UNIQUE (org_id, sha256)
);
CREATE INDEX IF NOT EXISTS idx_documents_org ON documents(org_id);

CREATE TABLE IF NOT EXISTS chunks (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  org_id      TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  page        INTEGER NOT NULL,                       -- 1-based
  chunk_index INTEGER NOT NULL,                       -- per document
  content     TEXT NOT NULL,
  embedding   BLOB NOT NULL,                          -- float32 LE, 384 dims, l2-normalized
  created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_org ON chunks(org_id);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(document_id, page);

-- Standalone FTS5 mirror, written in the same transaction as chunks.
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
  content,
  chunk_id    UNINDEXED,
  document_id UNINDEXED,
  org_id      UNINDEXED,
  page        UNINDEXED,
  tokenize = 'porter unicode61'
);

-- Deterministic policy rules. The LLM may only pick from these keys.
CREATE TABLE IF NOT EXISTS policy_rules (
  id                 TEXT PRIMARY KEY,
  org_id             TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  rule_key           TEXT NOT NULL,                   -- e.g. 'merit_gpa_min'
  kind               TEXT NOT NULL CHECK (kind IN ('boolean', 'choice', 'score')),
  label              TEXT NOT NULL,
  config_json        TEXT NOT NULL,                   -- op/value, options, weights…
  source_document_id TEXT REFERENCES documents(id) ON DELETE SET NULL,
  source_page        INTEGER,
  active             INTEGER NOT NULL DEFAULT 1,
  UNIQUE (org_id, rule_key)
);
CREATE INDEX IF NOT EXISTS idx_rules_org ON policy_rules(org_id, active);

CREATE TABLE IF NOT EXISTS questions (
  id              TEXT PRIMARY KEY,
  org_id          TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  question        TEXT NOT NULL,
  intent          TEXT,
  status          TEXT NOT NULL CHECK (status IN ('answered', 'insufficient', 'error')),
  answer          TEXT,
  references_json TEXT,                               -- [{document,page,chunk_id,snippet}]
  decisions_json  TEXT,                               -- full trace (no chain-of-thought)
  retrieval_json  TEXT,                               -- top chunk ids + fused scores
  degraded        INTEGER NOT NULL DEFAULT 0,
  llm_ms          INTEGER,
  decisions_ms    INTEGER,
  total_ms        INTEGER,
  error           TEXT,
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_questions_org_time ON questions(org_id, created_at DESC);
```

---

## Invariants

1. **Every child row carries `org_id`.** Even though `documents.org_id` could be joined, denormalizing it onto `chunks`, `policy_rules`, and `questions` makes "forgetting the tenant filter" impossible to hide and lets every query be a single-table `WHERE org_id = ?`.
2. **`chunks.org_id` must equal its document's `org_id`** — enforced in the ingest transaction and asserted in tests.
3. **Citations are chunk IDs**, so a reference can always be resolved back to `(document.filename, chunks.page)` — never model-authored text.
4. **Deletes cascade** documents → chunks → FTS rows (FTS rows are deleted explicitly by `document_id` in the same transaction, since virtual tables do not participate in FK cascades).
5. **`policy_rules.source_document_id`** ties every decision back to the page that justified it → the answer generator can quote the rule's source.
6. **No document contents in `organizations` or logs.** Only hashes, names, counts.
7. **`questions` never stores the token**, and the token is not logged; only `org_id` is recorded.

## Indexing / performance notes

- Vector search loads `SELECT id, embedding FROM chunks WHERE org_id = ?` into a cached `float32[n,384]` matrix per org; the cache key includes a `chunks_version` counter bumped on ingest/delete.
- FTS query: `SELECT chunk_id, bm25(chunks_fts) FROM chunks_fts WHERE chunks_fts MATCH ? AND org_id = ? ORDER BY rank LIMIT 20` (bound parameters).
- Prepared statements are cached by the `sqlite3` driver; all access goes through one `db.py` helper so the tenant filter is centralized.
- Expected size: 10 docs × 20 pages × ~3 chunks = 600 chunks/org ≈ 1 MB of embeddings. Trivial.

## Seed / migration

- `scripts/seed.py` creates the schema, two orgs, sample PDFs, chunks, embeddings, and `policy_rules` (org-specific).
- `scripts/reset.py` drops `data/app.db` and `data/uploads/` for a clean demo.
- No Alembic in the MVP; schema changes are applied via `schema.sql` (documented as a production gap).
