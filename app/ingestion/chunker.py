from __future__ import annotations

import re

_WS = re.compile(r"[ \t\u00a0]+")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;:])\s+|\n+")


def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _WS.sub(" ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _hard_split(text: str, target: int) -> list[str]:
    words = text.split()
    out: list[str] = []
    cur: list[str] = []
    size = 0
    for w in words:
        if size + len(w) + 1 > target and cur:
            out.append(" ".join(cur))
            cur, size = [], 0
        cur.append(w)
        size += len(w) + 1
    if cur:
        out.append(" ".join(cur))
    return out


def chunk_page(text: str, target: int = 800, overlap: int = 150) -> list[str]:
    """Chunk one page of text, preserving sentence boundaries, ~800 chars with 150 overlap."""
    text = normalize(text)
    if not text:
        return []

    pieces: list[str] = []
    for paragraph in text.split("\n\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        for sentence in _SENTENCE_SPLIT.split(paragraph):
            sentence = sentence.strip()
            if not sentence:
                continue
            if len(sentence) > target * 2:
                pieces.extend(_hard_split(sentence, target))
            else:
                pieces.append(sentence)

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current} {piece}".strip() if current else piece
        if len(candidate) <= target:
            current = candidate
            continue

        if current:
            chunks.append(current)
            tail = current[-overlap:]
            cut = tail.find(" ")
            if cut > 0:
                tail = tail[cut + 1 :]
            current = f"{tail} {piece}".strip()
            if len(current) > target:
                chunks.extend(_hard_split(current, target))
                current = ""
        else:
            chunks.extend(_hard_split(piece, target))

    if current:
        chunks.append(current)

    # Drop tiny tail fragments that add no retrieval value.
    return [c for c in chunks if len(c) >= 40] or chunks
