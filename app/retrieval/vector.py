from __future__ import annotations

import threading

import numpy as np

from ..config import settings

_model = None
_model_lock = threading.Lock()

# org_id -> ((chunk_count, max_chunk_id), matrix[n, dim], ids[])
_cache: dict[str, tuple[tuple[int, int], np.ndarray, list[int]]] = {}


def get_model():
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from model2vec import StaticModel

                _model = StaticModel.from_pretrained(settings.embedding_model)
    return _model


def embed_texts(texts: list[str]) -> np.ndarray:
    if not texts:
        return np.zeros((0, settings.embedding_dim), dtype=np.float32)
    vectors = np.asarray(get_model().encode(list(texts)), dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vectors / norms


def invalidate(org_id: str) -> None:
    _cache.pop(org_id, None)


def _load(conn, org_id: str) -> tuple[np.ndarray, list[int]]:
    signature = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(MAX(id), 0) AS m FROM chunks WHERE org_id = ?",
        (org_id,),
    ).fetchone()
    key = (int(signature["n"]), int(signature["m"]))

    cached = _cache.get(org_id)
    if cached and cached[0] == key:
        return cached[1], cached[2]

    rows = conn.execute(
        "SELECT id, embedding FROM chunks WHERE org_id = ? ORDER BY id",
        (org_id,),
    ).fetchall()

    if not rows:
        matrix = np.zeros((0, settings.embedding_dim), dtype=np.float32)
        ids: list[int] = []
    else:
        ids = [int(r["id"]) for r in rows]
        matrix = np.vstack(
            [np.frombuffer(r["embedding"], dtype=np.float32) for r in rows]
        ).astype(np.float32)

    _cache[org_id] = (key, matrix, ids)
    return matrix, ids


def search(conn, org_id: str, query: str, limit: int = 20) -> list[dict]:
    """Cosine similarity over the org's chunks only. org_id is mandatory."""
    matrix, ids = _load(conn, org_id)
    if not ids:
        return []

    query_vec = embed_texts([query])[0]
    scores = matrix @ query_vec
    top = np.argsort(-scores)[: max(1, limit)]
    return [
        {"chunk_id": ids[i], "score": float(scores[i])}
        for i in top
        if float(scores[i]) > 0.0
    ]
