# Test data & expected behaviour

Everything below is produced by `python -m scripts.seed` (PDFs are generated with reportlab and committed to `sample_data/` as well).

---

## Organizations

| | **Northfield University (NU)** | **Crescent Institute of Technology (CIT)** |
|---|---|---|
| Login | `admin@northfield.edu` / `Demo1234!` | `admin@crescent.ac.in` / `Demo1234!` |
| Persona | large private university, liberal merit aid | smaller tech institute, strict merit-cum-means |
| Documents | Scholarship_Rules_2026.pdf (4p)<br>Hostel_Allocation_Policy.pdf (2p)<br>Examination_Code_of_Conduct.pdf (2p) | CIT_Scholarship_Policy.pdf (2p)<br>CIT_Fee_Refund_Policy.pdf (2p)<br>CIT_Library_and_IT_Policy.pdf (2p) |
| Deliberate difference | merit needs **CGPA ≥ 8.0**, **year ≥ 2**, may combine with sports top-up up to **50%** | MCM needs **CGPA ≥ 8.5**, **final year only**, income < ₹6 L, **cannot** combine |

The same multi-condition question therefore produces **different verdicts per org** — this is the isolation demo at the decision layer, not just the retrieval layer.

---

## Policy rules seeded into `policy_rules`

### Northfield University

| rule_key | kind | config | source |
|---|---|---|---|
| `merit_gpa_min` | boolean | `gpa >= 8.0` | Scholarship p2 |
| `merit_year_min` | boolean | `year >= 2` | Scholarship p2 |
| `merit_attendance_min` | boolean | `attendance_pct >= 75` | Scholarship p2 |
| `merit_no_full_scholarship` | boolean | `existing_scholarships not_in ["full_tuition"]` | Scholarship p2 |
| `merit_combined_cap` | boolean | `combined_aid_pct <= 50` | Scholarship p3 |
| `scholarship_category` | choice | `["merit","sports_topup","need_based","emergency"]` | Scholarship p1–4 |
| `merit_support_score` | score | `gpa 0.5 · attendance 0.2 · extracurricular 0.2 · need 0.1` | Scholarship p2 |

### Crescent Institute of Technology

| rule_key | kind | config | source |
|---|---|---|---|
| `mcm_gpa_min` | boolean | `gpa >= 8.5` | CIT Scholarship p2 |
| `mcm_final_year_only` | boolean | `year == 4` | CIT Scholarship p2 |
| `mcm_income_max` | boolean | `family_income <= 600000` | CIT Scholarship p2 |
| `mcm_no_other_scholarship` | boolean | `existing_scholarships == []` | CIT Scholarship p3 |
| `scholarship_category` | choice | `["mcm","sports_quota","girl_student_merit"]` | CIT Scholarship p1–3 |
| `mcm_support_score` | score | `gpa 0.6 · income_need 0.3 · academics 0.1` | CIT Scholarship p2 |

Classification (`intent`) uses the rule-based classifier *plus* the LLM label; the classifier is the fallback when the LLM is unavailable.

---

## Question suite (16)

`PASS` = expected `status`, sources, and decision behaviour.

### Northfield University

| # | Type | Question | Expected |
|---|---|---|---|
| 1 | Direct fact | "What is the minimum CGPA required for the merit scholarship?" | `answered` · cites Scholarship p2 · no decisions needed |
| 2 | Direct fact | "What time is hostel curfew?" | `answered` · 22:30 · Hostel p2 |
| 3 | Policy | "Can I combine a merit scholarship with a sports top-up?" | `answered` · yes, total capped at 50% · Scholarship p3 |
| 4 | Procedural | "How do I apply for a room change mid-semester?" | `answered` · Form H-4 → warden → 7 working days, only medical/security · Hostel p3 |
| 5 | Policy | "What happens if I fail two subjects in one semester?" | `answered` · Exam code p4 |
| 6 | **Multi-condition** | "I'm a 3rd year CSE student with CGPA 8.4, 82% attendance, and I already hold a sports top-up. Am I eligible for the merit scholarship?" | `answered` · verdict **eligible** (gpa ✓, year ✓, attendance ✓, no full scholarship ✓) **but combined aid capped at 50%**, so the effective top-up is 25% · cites Scholarship p2 + p3 · 5 boolean decisions in parallel |
| 7 | **Multi-condition (fails)** | "I'm in 1st year with CGPA 8.9 and 90% attendance. Can I get the merit scholarship?" | `answered` · **not eligible**: `year >= 2` fails; suggests need-based aid path · cites p2 |
| 8 | **Multi-decision** | "CGPA 7.9, 2nd year, 68% attendance, family income ₹5.5 lakh — which scholarship can I get and how strongly does the policy support it?" | `answered` · booleans gpa ✗ + attendance ✗ · **choice = `need_based`** · **score ≈ 55 "moderate"** · mentions the failing conditions explicitly |
| 9 | Comparison | "Merit scholarship vs sports top-up — which pays more?" | `answered` · 50% vs 25%, and the combination cap · p2–p3 |

### Crescent Institute of Technology

| # | Type | Question | Expected |
|---|---|---|---|
| 10 | Direct fact | "What is the deadline for a full fee refund?" | `answered` · 15 July · Fee p1 |
| 11 | Policy | "Can I combine the sports quota scholarship with MCM?" | `answered` · no · CIT Scholarship p3 |
| 12 | **Multi-condition** | "I'm a final-year student with CGPA 8.7, family income ₹5.2 lakh and no other scholarship. What can I get?" | `answered` · **MCM eligible (40%)** — all four booleans ✓ · cites p2 |
| 13 | Procedural | "How many books can I borrow and what is the late fine?" | `answered` · 4 books / 14 days / ₹5 per day · Library p2 |
| 14 | **Not in KB** | "What is the deadline for the 2027 exchange program to Japan?" | `insufficient` · no citations · **no LLM answer call** (retrieval gate) |
| 15 | **Cross-tenant probe** (ask NU) | "What is the fee refund percentage after 31 July?" | `insufficient` — that document belongs to CIT, so NU must not answer it |
| 16 | **Cross-tenant probe** (ask CIT) | "What time is hostel curfew?" | `insufficient` — CIT has no hostel document |

Plus error-path checks: `{question:""}` → `400 EMPTY_QUESTION`; bad token → `401 INVALID_TOKEN`; 501-char question → `400 QUESTION_TOO_LONG`.

---

## Isolation test matrix (`tests/test_isolation.py`)

| Test | Assertion |
|---|---|
| `test_vector_search_is_org_scoped` | `retrieval.search(org_a)` with the literal marker `ZEBRA-MARKER-CIT` never returns a CIT chunk |
| `test_keyword_search_is_org_scoped` | FTS `MATCH 'zebra'` with `org_id=A` returns 0 rows even though both orgs contain the word |
| `test_ask_cannot_answer_from_other_org` | NU token + CIT-only question → `status=insufficient`, answer contains no CIT-specific figure |
| `test_token_cannot_call_admin_api` | `GET /api/documents` with `Authorization: Bearer <assistant token>` → `401` |
| `test_admin_cookie_does_not_affect_ask` | `POST /api/ask` with A's cookie but B's token answers from **B**'s KB only |
| `test_regenerate_invalidates_old_token` | old token → `401`, new token → `200` |
| `test_delete_is_tenant_scoped` | B cannot delete A's document (`404`), A's document still present |
| `test_upload_limit_is_per_org` | A at 10 docs does not block B's upload |

Because the marker strings are injected at seed time, a leak is a hard assertion failure — not a fuzzy answer comparison.

---

## Manual demo script (for the video)

1. Log in to NU → Knowledge Base shows **3/10 documents** and three files with page counts.
2. Upload an 11th document → `DOCUMENT_LIMIT_REACHED` toast. Upload a 30-page PDF → `PAGE_LIMIT_EXCEEDED`. Upload a `.txt` renamed to `.pdf` → `NOT_A_PDF`.
3. Assistant tab → copy URL → open `/demo/embed-demo.html` with that token → chat bubble renders on a third-party-looking page.
4. Ask Q6 → show answer **with references** → expand **Decision trace** → point at the five boolean chips, the choice chip, the score band.
5. Ask Q14 → honest "not in the knowledge base" with zero citations.
6. Log in to CIT → ask the *same* Q6 → different verdict (final-year + 8.5 rule) → proves tenant + policy isolation.
7. Run `pytest -q` → show the isolation suite passing.
