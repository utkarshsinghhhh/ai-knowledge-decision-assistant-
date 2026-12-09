from __future__ import annotations

import re

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for",
    "from", "has", "have", "how", "i", "if", "in", "is", "it", "its", "me", "my",
    "of", "on", "or", "our", "the", "their", "them", "there", "this", "to", "was",
    "we", "what", "when", "where", "which", "who", "why", "will", "with", "you",
    "your", "am", "should", "would", "could", "any", "about",
}

_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._%-]*")


def build_match_query(question: str, max_terms: int = 12) -> str:
    tokens = [t.lower().strip(".,;:!?") for t in _TOKEN.findall(question)]
    terms: list[str] = []
    for token in tokens:
        if len(token) < 2 or token in STOPWORDS:
            continue
        if token not in terms:
            terms.append(token)
        if len(terms) >= max_terms:
            break
    if not terms:
        return ""
    return " OR ".join(f'"{t}"' for t in terms)


def search(conn, org_id: str, question: str, limit: int = 20) -> list[dict]:
    """FTS5 BM25 search, strictly scoped to one organization."""
    match = build_match_query(question)
    if not match:
        return []

    try:
        rows = conn.execute(
            """
            SELECT chunk_id, bm25(chunks_fts) AS score
            FROM chunks_fts
            WHERE chunks_fts MATCH ? AND org_id = ?
            ORDER BY score
            LIMIT ?
            """,
            (match, org_id, limit),
        ).fetchall()
    except Exception:
        return []

    return [{"chunk_id": int(r["chunk_id"]), "score": float(r["score"])} for r in rows]
