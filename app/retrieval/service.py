from __future__ import annotations

from dataclasses import dataclass, field

from ..config import settings
from . import fuse, keyword, normalize, vector


@dataclass
class ContextChunk:
    chunk_id: int
    document_id: str
    filename: str
    page: int
    content: str
    vector_score: float = 0.0
    fused_score: float = 0.0
    keyword_rank: int | None = None


@dataclass
class RetrievalResult:
    contexts: list[ContextChunk] = field(default_factory=list)
    top_vector_score: float = 0.0
    keyword_hits: int = 0
    normalized_question: str = ""

    @property
    def empty(self) -> bool:
        return not self.contexts


def search(conn, org_id: str, question: str, top_k: int | None = None) -> RetrievalResult:
    """Hybrid retrieval for one organization. org_id is required and never defaulted."""
    top_k = top_k or settings.retrieval_top_k

    # Repair typos / run-together words against this org's vocabulary. Only the
    # retrieval query is normalized; the original question still reaches the LLM.
    query = normalize.normalize_question(conn, org_id, question)

    dense = vector.search(conn, org_id, query, limit=20)
    sparse = keyword.search(conn, org_id, query, limit=20)
    fused = fuse.fuse(dense, sparse, limit=top_k)

    if not fused:
        return RetrievalResult()

    ids = [f["chunk_id"] for f in fused]
    placeholders = ",".join("?" for _ in ids)
    rows = conn.execute(
        f"""
        SELECT c.id, c.document_id, c.page, c.content, d.filename
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE c.org_id = ? AND c.id IN ({placeholders})
        """,
        (org_id, *ids),
    ).fetchall()

    by_id = {int(r["id"]): r for r in rows}
    contexts: list[ContextChunk] = []
    for item in fused:
        row = by_id.get(item["chunk_id"])
        if row is None:  # deleted between ranking and fetch
            continue
        contexts.append(
            ContextChunk(
                chunk_id=int(row["id"]),
                document_id=row["document_id"],
                filename=row["filename"],
                page=int(row["page"]),
                content=row["content"],
                vector_score=item["vector_score"],
                fused_score=item["fused"],
                keyword_rank=item["keyword_rank"],
            )
        )

    return RetrievalResult(
        contexts=contexts,
        top_vector_score=dense[0]["score"] if dense else 0.0,
        keyword_hits=len(sparse),
        normalized_question=query,
    )


def has_evidence(result: RetrievalResult) -> bool:
    """Deterministic gate: refuse before the LLM when retrieval is too weak.

    Strong dense similarity is accepted on its own. A middling score needs at
    least one keyword hit, which filters out questions that merely share common
    words with a document (e.g. a CIT question against NU's hostel policy).
    """
    if not result.contexts:
        return False
    if result.top_vector_score >= settings.strong_evidence_threshold:
        return True
    return (
        result.top_vector_score >= settings.insufficient_threshold
        and result.keyword_hits >= 1
    )


def label(index: int) -> str:
    return f"S{index + 1}"
