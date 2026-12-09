from __future__ import annotations

RRF_K = 60


def fuse(
    dense: list[dict],
    sparse: list[dict],
    limit: int = 8,
    k: int = RRF_K,
) -> list[dict]:
    """Reciprocal Rank Fusion over the dense and keyword result lists."""
    fused: dict[int, dict] = {}

    for rank, item in enumerate(dense):
        entry = fused.setdefault(
            item["chunk_id"],
            {"chunk_id": item["chunk_id"], "fused": 0.0, "vector_score": 0.0, "keyword_rank": None},
        )
        entry["fused"] += 1.0 / (k + rank + 1)
        entry["vector_score"] = item["score"]

    for rank, item in enumerate(sparse):
        entry = fused.setdefault(
            item["chunk_id"],
            {"chunk_id": item["chunk_id"], "fused": 0.0, "vector_score": 0.0, "keyword_rank": None},
        )
        entry["fused"] += 1.0 / (k + rank + 1)
        entry["keyword_rank"] = rank + 1

    ranked = sorted(fused.values(), key=lambda e: e["fused"], reverse=True)
    return ranked[:limit]
