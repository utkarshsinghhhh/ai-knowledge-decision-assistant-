# API contract

Base URL: `http://localhost:8000`

Two independent trust domains:

- **Admin API** (`/api/auth/*`, `/api/documents*`, `/api/assistant*`, `/api/usage/*`) — requires the `sid` session cookie.
- **Public API** (`/api/ask`) — requires only the assistant token in the JSON body. It **ignores** cookies and can never read admin resources.

All responses are JSON except the HTML pages (`/`, `/login`, `/dashboard/*`, `/embed/{token}`) and static assets.

---

## 1. Auth

### `POST /api/auth/register`

```json
{ "org_name": "Northfield University", "email": "admin@northfield.edu", "password": "Demo1234!" }
```

`201` → creates org + session cookie.

```json
{ "organization": { "id": "9f2c…", "name": "Northfield University", "email": "admin@northfield.edu" } }
```

Validation: org name 2–80 chars, valid email, password ≥ 8 chars. Duplicate email → `409 EMAIL_TAKEN`.

### `POST /api/auth/login`

```json
{ "email": "admin@northfield.edu", "password": "Demo1234!" }
```

`200` → session cookie (`sid`, httpOnly, SameSite=Lax, 7 days). Wrong credentials → `401 INVALID_CREDENTIALS` (same message for unknown email and bad password).

### `POST /api/auth/logout` → `204`, clears cookie + deletes session row.

### `GET /api/auth/me` → `200` `{ organization, usage: {...} }`, or `401 UNAUTHORIZED`.

---

## 2. Documents (admin)

### `GET /api/documents`

```json
{
  "limits": { "max_documents": 10, "max_pages": 20, "max_size_mb": 10 },
  "documents": [
    {
      "id": "d1a…", "filename": "Scholarship_Rules.pdf", "size_bytes": 182340,
      "page_count": 6, "status": "ready", "chunks": 27,
      "created_at": "2026-12-08T10:12:00Z"
    }
  ]
}
```

### `POST /api/documents` (multipart/form-data, field `file`)

`201` → `{ "document": { ... } }`

| Status | Code | When |
|---|---|---|
| 400 | `EMPTY_FILE` | 0 bytes |
| 413 | `FILE_TOO_LARGE` | > 10 MB (`details.max_mb`) |
| 415 | `NOT_A_PDF` | magic bytes ≠ `%PDF-` |
| 422 | `INVALID_PDF` | pypdf cannot parse |
| 422 | `ENCRYPTED_PDF` | password-protected |
| 422 | `NO_EXTRACTABLE_TEXT` | scanned/image-only PDF |
| 422 | `PAGE_LIMIT_EXCEEDED` | `details.page_count > 20` |
| 409 | `DOCUMENT_LIMIT_REACHED` | already 10 docs (`details.max_documents`) |
| 409 | `DUPLICATE_DOCUMENT` | same SHA-256 already in this org |

Every error carries a user-facing `message` shown verbatim in the dashboard toast.

### `DELETE /api/documents/{id}` → `204`. Deletes file, chunks, FTS rows, and bumps the vector cache version. `404 DOCUMENT_NOT_FOUND` if it belongs to another org (never `403` — no existence leak).

---

## 3. Assistant (admin)

### `GET /api/assistant`

```json
{
  "assistant_url": "http://localhost:8000/embed/V1rT…",
  "token_masked": "V1rTq2Lm…",
  "embed_snippet": "<iframe src=\"http://localhost:8000/embed/V1rT…\" ...></iframe>",
  "script_snippet": "<script src=\"http://localhost:8000/static/js/embed.js\" data-token=\"V1rT…\"></script>",
  "created_at": "2026-12-08T10:00:00Z"
}
```

### `POST /api/assistant/regenerate` → `200` with a new token; the previous token stops working **immediately** (single row update, no grace period).

---

## 4. Public — ask

### `POST /api/ask`

```json
{ "token": "V1rTq2Lm…", "question": "I'm in 3rd year CSE with CGPA 8.4 and a sports scholarship. Am I eligible for a merit scholarship?" }
```

`200` — answered:

```json
{
  "status": "answered",
  "answer": "No. Your CGPA (8.4) and year meet the merit criteria, but Section 3.2 of the Scholarship Rules bars students already holding a scholarship from a second one. Your sports scholarship makes you eligible for the 25% sports top-up instead. Section 3.2 also requires 75% attendance to be verified before the top-up is confirmed.",
  "references": [
    { "document": "Scholarship_Rules.pdf", "page": 4, "snippet": "3.2 A student already receiving …", "chunk_id": 118 },
    { "document": "Scholarship_Rules.pdf", "page": 6, "snippet": "Sports Excellence top-up …", "chunk_id": 131 }
  ],
  "decision_trace": {
    "intent": "multi_condition_decision",
    "slots": { "gpa": 8.4, "year": 3, "existing_scholarships": ["sports"] },
    "decisions": [
      { "rule_key": "merit_gpa_min", "kind": "boolean", "passed": true, "explanation": "8.4 >= 8.0" },
      { "rule_key": "merit_year_min", "kind": "boolean", "passed": true, "explanation": "year 3 >= 2" },
      { "rule_key": "merit_no_other_scholarship", "kind": "boolean", "passed": false, "explanation": "holds sports scholarship" },
      { "rule_key": "scholarship_category", "kind": "choice", "value": "sports_topup" },
      { "rule_key": "merit_support_score", "kind": "score", "value": 61, "band": "moderate" }
    ],
    "combined": { "verdict": "not_eligible", "category": "sports_topup", "failed": ["merit_no_other_scholarship"] }
  },
  "meta": { "org_id": "9f2c…", "retrieved": 8, "degraded": false, "total_ms": 1840 }
}
```

`200` — honest no-answer (no LLM call when retrieval is empty):

```json
{
  "status": "insufficient",
  "answer": "This organization's knowledge base does not contain information about the 2027 Japan exchange program, so I can't answer that. You can ask about scholarships, hostel allocation, or examination policy.",
  "references": [],
  "meta": { "retrieved": 0, "degraded": false, "total_ms": 34 }
}
```

### Error catalogue for `/api/ask`

| Status | Code | Message shown to visitor |
|---|---|---|
| 400 | `EMPTY_QUESTION` | "Please type a question." |
| 400 | `QUESTION_TOO_LONG` | "Please keep questions under 500 characters." |
| 401 | `INVALID_TOKEN` | "This assistant link is invalid or has been regenerated." |
| 429 | `RATE_LIMITED` | "Too many questions — please wait a moment." |
| 503 | `ASSISTANT_UNAVAILABLE` | "The assistant is temporarily unavailable. Please try again." (LLM + decision failure with no fallback) |
| 500 | `INTERNAL_ERROR` | generic; details only in server logs |

Error envelope:

```json
{ "error": { "code": "INVALID_TOKEN", "message": "…", "details": {} } }
```

---

## 5. Usage (admin)

### `GET /api/usage/summary`

```json
{
  "questions_total": 42,
  "answered": 33,
  "insufficient": 7,
  "errors": 2,
  "avg_latency_ms": 1710,
  "documents": 6,
  "recent": [
    { "question": "Am I eligible for a merit scholarship?", "status": "answered", "created_at": "…" }
  ]
}
```

---

## 6. HTML routes

| Route | Auth | Purpose |
|---|---|---|
| `/` | public | marketing/landing + login CTA |
| `/login`, `/register` | public | forms |
| `/dashboard` | session | overview cards + limits + recent activity |
| `/dashboard/knowledge` | session | upload, list, delete |
| `/dashboard/assistant` | session | URL, embed snippets, regenerate, live preview |
| `/dashboard/usage` | session | question log table |
| `/embed/{token}` | token | standalone chat widget (iframe-friendly) |
| `/demo/embed-demo.html` | public | external page demonstrating the embed |
