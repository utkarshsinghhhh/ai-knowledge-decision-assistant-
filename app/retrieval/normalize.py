"""Deterministic query normalization for retrieval.

Visitors type typos and run words together (``minimumcriteria``). A static
embedding model and FTS5 both miss those, so the evidence gate would refuse a
question the knowledge base can actually answer.

This module repairs a query against the organization's *own* vocabulary before
retrieval. It never adds words that are not already in the question; it only
corrects a mis-spelling or splits two words typed together. The original
question is what reaches the LLM, so the answer still reflects what was asked.
"""

from __future__ import annotations

import difflib
import re
import threading

_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9']*")

# org_id -> ((chunk_count, max_chunk_id), vocabulary)
_CACHE: dict[str, tuple[tuple[int, int], frozenset[str]]] = {}
_LOCK = threading.Lock()

_WHOLE_CUTOFF = 0.9
_PART_CUTOFF = 0.88
_WHOLE_MIN_LEN = 6
_SPLIT_MIN_LEN = 8

# Common Hinglish/Hindi words used in policy questions. Mapped only to English
# equivalents that may appear in the org vocabulary / policy text; this improves
# retrieval for mixed-language queries without changing the original question
# shown to the LLM.
_HINGLISH = {
    "mera": "my",
    "meri": "my",
    "meray": "my",
    "mujhe": "me",
    "mujhko": "me",
    "mai": "i",
    "main": "i",
    "hain": "is",
    "hai": "is",
    "hoon": "am",
    "hun": "am",
    "tha": "was",
    "thi": "was",
    "kya": "what",
    "kaise": "how",
    "kab": "when",
    "kyun": "why",
    "kyu": "why",
    "aur": "and",
    "ya": "or",
    "nahi": "not",
    "nahin": "not",
    "bina": "without",
    "saal": "year",
    "sal": "year",
    "umar": "age",
    "ayush": "age",
    "aged": "age",
    "ke": "for",
    "ki": "of",
    "ka": "of",
    "ko": "to",
    "se": "from",
    "mein": "in",
    "me": "in",
    "par": "on",
    "liye": "for",
    "wala": "with",
    "wali": "with",
    "le": "take",
    "lena": "take",
    "sakta": "can",
    "sakti": "can",
    "sakte": "can",
    "kar": "do",
    "karna": "do",
    "hoga": "will",
    "hona": "be",
    "chahiye": "should",
    "mil": "get",
    "milega": "get",
    "milegi": "get",
    "pa": "get",
    "pana": "get",
    "eligible": "eligible",
    "eligibility": "eligibility",
    "membership": "membership",
    "active": "active",
    "medical": "medical",
    "clearance": "clearance",
    "training": "training",
    "personal": "personal",
    "trainer": "trainer",
    "session": "session",
    "class": "class",
    "cancel": "cancel",
    "refund": "refund",
    "fee": "fee",
    "fees": "fees",
    "policy": "policy",
    "rules": "rules",
    "documents": "documents",
}

# Words a policy question commonly uses but a document may phrase differently
# ("eligibility conditions" vs "criteria"). Including them only helps split
# run-together queries; they never add context to retrieval on their own.
_EXTRA_TERMS = frozenset(
    """
    about academic admission admissions applicant application apply applying
    attend attendance award awarded bachelor candidate certificate completed
    condition conditions course criteria criterion deadline deadlines degree
    department document documents eligibility eligible enrolled enrolment
    enrollment exam examination fee fees final first fourth full grade grades
    graduation hostel information international marks maximum minimum obtain
    office page pages payment percentage policy policies procedure program
    programme qualification qualifications refund requirement requirements
    required rule rules scholarship scholarships second semester student
    students study third tuition university year years
    """.split()
)


def invalidate(org_id: str) -> None:
    _CACHE.pop(org_id, None)


def _vocabulary(conn, org_id: str) -> frozenset[str]:
    signature = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(MAX(id), 0) AS m FROM chunks WHERE org_id = ?",
        (org_id,),
    ).fetchone()
    key = (int(signature["n"]), int(signature["m"]))

    cached = _CACHE.get(org_id)
    if cached and cached[0] == key:
        return cached[1]

    rows = conn.execute(
        "SELECT content FROM chunks WHERE org_id = ?", (org_id,)
    ).fetchall()
    words: set[str] = set()
    for row in rows:
        for token in _TOKEN.findall(row["content"]):
            token = token.lower()
            if len(token) >= 3:
                words.add(token)

    vocabulary = frozenset(words) | _EXTRA_TERMS
    with _LOCK:
        _CACHE[org_id] = (key, vocabulary)
    return vocabulary


def _match(part: str, vocabulary: frozenset[str]) -> str | None:
    if part in vocabulary:
        return part
    if len(part) < 4:
        return None
    matches = difflib.get_close_matches(part, vocabulary, n=1, cutoff=_PART_CUTOFF)
    return matches[0] if matches else None


def _repair(token: str, vocabulary: frozenset[str]) -> list[str]:
    if token in vocabulary or len(token) < _WHOLE_MIN_LEN:
        return [token]

    # Whole-token mis-spelling: "scoholrship" -> "scholarship".
    matches = difflib.get_close_matches(token, vocabulary, n=1, cutoff=_WHOLE_CUTOFF)
    if matches:
        return [matches[0]]

    if len(token) < _SPLIT_MIN_LEN:
        return [token]

    # Two words typed together. Prefer a split where both halves are known.
    best: tuple[float, str, str] | None = None
    for index in range(4, len(token) - 3):
        left, right = token[:index], token[index:]
        left_match = _match(left, vocabulary)
        right_match = _match(right, vocabulary)
        if left_match and right_match:
            score = difflib.SequenceMatcher(None, left, left_match).ratio() + (
                difflib.SequenceMatcher(None, right, right_match).ratio()
            )
            if best is None or score > best[0]:
                best = (score, left_match, right_match)
    if best is not None:
        return [best[1], best[2]]

    # Half-known split: an exact known prefix plus whatever follows. Only an
    # exact prefix is accepted so a fuzzy near-prefix cannot swallow a letter
    # ("minimumcriteria" must not become "minimum" + "riteria").
    for index in range(len(token) - 4, 3, -1):
        left, right = token[:index], token[index:]
        if left in vocabulary:
            return [left, right]

    return [token]


def normalize(question: str, vocabulary: frozenset[str]) -> str:
    """Correct/split tokens using the org vocabulary; keep numbers and the rest."""
    words: list[str] = []
    for raw in question.split():
        core = raw.strip(".,;:!?()[]{}\"'`“”‘’")
        if not core:
            continue
        lowered = core.lower()
        if lowered.isalpha():
            mapped = _HINGLISH.get(lowered)
            if mapped:
                words.extend(mapped.split())
                continue
            words.extend(_repair(lowered, vocabulary))
        else:
            words.append(core)
    return " ".join(words)


def normalize_question(conn, org_id: str, question: str) -> str:
    return normalize(question, _vocabulary(conn, org_id))
