PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS organizations (
  id                     TEXT PRIMARY KEY,
  name                   TEXT NOT NULL,
  email                  TEXT NOT NULL COLLATE NOCASE UNIQUE,
  password_hash          TEXT NOT NULL,
  assistant_token_hash   TEXT NOT NULL UNIQUE,
  assistant_token_enc    TEXT NOT NULL,
  assistant_token_prefix TEXT NOT NULL,
  created_at             TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  id         TEXT PRIMARY KEY,
  org_id     TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_org ON sessions(org_id);

CREATE TABLE IF NOT EXISTS documents (
  id         TEXT PRIMARY KEY,
  org_id     TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  filename   TEXT NOT NULL,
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
  page        INTEGER NOT NULL,
  chunk_index INTEGER NOT NULL,
  content     TEXT NOT NULL,
  embedding   BLOB NOT NULL,
  created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_org ON chunks(org_id);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(document_id, page);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
  content,
  chunk_id    UNINDEXED,
  document_id UNINDEXED,
  org_id      UNINDEXED,
  page        UNINDEXED,
  tokenize = 'porter unicode61'
);

CREATE TABLE IF NOT EXISTS policy_rules (
  id                 TEXT PRIMARY KEY,
  org_id             TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  rule_key           TEXT NOT NULL,
  kind               TEXT NOT NULL CHECK (kind IN ('boolean', 'choice', 'score')),
  label              TEXT NOT NULL,
  config_json        TEXT NOT NULL,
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
  references_json TEXT,
  decisions_json  TEXT,
  retrieval_json  TEXT,
  degraded        INTEGER NOT NULL DEFAULT 0,
  llm_ms          INTEGER,
  decisions_ms    INTEGER,
  total_ms        INTEGER,
  error           TEXT,
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_questions_org_time ON questions(org_id, created_at DESC);
