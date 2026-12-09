from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from ..decisions.types import Combined, Decision
from ..retrieval.service import ContextChunk, label
from . import prompts
from .groq_client import LLMError, chat_json

log = logging.getLogger(__name__)

_NUMBERS = re.compile(r"\d+(?:[.,]\d+)?")
_LABEL = re.compile(r"^S(\d+)$")
_RUPEE_GLYPH = re.compile(r"[₹₨]")


def _normalize_text(text: str) -> str:
    """Normalize common PDF/extraction glyph issues without changing meaning."""
    if not text:
        return ""
    cleaned = text.replace("\u00a0", " ")
    cleaned = _RUPEE_GLYPH.sub("Rs ", cleaned)
    # Some extracted PDFs render the rupee symbol as a boxed glyph or mojibake.
    cleaned = cleaned.replace("■", "Rs ").replace("�,1", "Rs ").replace("nRs", "Rs")
    # Common demo-PDF artifact where rupee became 'n' before digits (n700).
    cleaned = re.sub(r"(?<![A-Za-z])n(?=\s?\d)", "Rs ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


@dataclass
class AnswerResult:
    answer: str
    references: list[dict] = field(default_factory=list)
    insufficient: bool = False
    degraded: bool = False
    usage: dict = field(default_factory=dict)


def insufficient_message(org_name: str, document_names: list[str]) -> str:
    topics = ", ".join(name.rsplit(".pdf", 1)[0].replace("_", " ") for name in document_names[:4])
    base = f"I couldn't find that in {org_name}'s knowledge base, so I won't guess."
    if topics:
        base += f" The knowledge base currently covers: {topics}."
    base += " Try rephrasing the question or asking about one of those topics."
    return base


def _context_block(contexts: list[ContextChunk]) -> str:
    return "\n\n".join(
        f"[{label(i)}] {c.filename} — Page {c.page}\n{c.content}" for i, c in enumerate(contexts)
    )


def _decisions_block(combined: Combined, decisions: list[Decision], missing: list[str]) -> str:
    lines = [f"verdict: {combined.verdict}"]
    if combined.category:
        lines.append(f"category: {combined.category}")
    if combined.failed:
        lines.append("failed conditions: " + ", ".join(combined.failed))
    if combined.score and combined.score.get("value") is not None:
        lines.append(f"support score: {combined.score['value']:g}/100 ({combined.score['band']})")
    if missing:
        lines.append("missing inputs: " + ", ".join(missing))
    for decision in decisions:
        status = (
            "error" if decision.error
            else "missing" if decision.missing
            else "met" if decision.passed
            else "not met"
        )
        value = decision.value if decision.value is not None else decision.score
        lines.append(f"- {decision.label} [{status}]: {decision.explanation}")
        if decision.source:
            lines.append(f"  source: {decision.source}")
    return "\n".join(lines)


def _reference(context: ContextChunk) -> dict:
    snippet = _normalize_text(context.content)
    if len(snippet) > 220:
        snippet = snippet[:217].rstrip() + "..."
    return {
        "document": context.filename,
        "page": context.page,
        "chunk_id": context.chunk_id,
        "snippet": snippet,
    }


def _numbers_supported(answer: str, allowed_text: str) -> list[str]:
    allowed = {token.replace(",", "") for token in _NUMBERS.findall(allowed_text)}
    found = [token.replace(",", "") for token in _NUMBERS.findall(answer)]
    unsupported = []
    for token in found:
        if token in allowed:
            continue
        # single digits are commonly enumerations / section markers
        if len(token) == 1:
            continue
        unsupported.append(token)
    return list(dict.fromkeys(unsupported))


def _extractive(contexts: list[ContextChunk]) -> AnswerResult:
    picked = contexts[:2]
    sentences: list[str] = []
    for context in picked:
        parts = re.split(r"(?<=[.!?])\s+", _normalize_text(context.content))
        sentences.extend(parts[:2])
    text = " ".join(s.strip() for s in sentences if s.strip())
    text = text[:900] or "The knowledge base contains related text but it could not be summarised."
    text += " (Generated in fallback mode - the language model was unavailable.)"
    return AnswerResult(
        answer=_normalize_text(text),
        references=[_reference(c) for c in picked],
        insufficient=False,
        degraded=True,
    )


async def compose(
    question: str,
    contexts: list[ContextChunk],
    decisions: list[Decision],
    combined: Combined,
    missing: list[str],
    org_name: str,
    document_names: list[str],
) -> AnswerResult:
    if not contexts:
        return AnswerResult(
            answer=insufficient_message(org_name, document_names),
            insufficient=True,
        )

    from ..config import settings

    if not settings.llm_enabled:
        result = _extractive(contexts)
        result.insufficient = False
        return result

    context_block = _context_block(contexts)
    decisions_block = _decisions_block(combined, decisions, missing)
    system = prompts.ANSWER_SYSTEM.format(org_name=org_name)
    user = prompts.ANSWER_USER.format(
        decisions=decisions_block, context=context_block, question=question
    )

    usage: dict = {}
    raw: dict = {}
    try:
        raw, usage = await chat_json(system, user, max_tokens=900, temperature=0.2)
    except LLMError as exc:
        log.warning("answer generation failed: %s", exc)
        return _extractive(contexts)

    used_labels = raw.get("used_sources") or []
    if not isinstance(used_labels, list):
        used_labels = []

    refs: list[dict] = []
    for item in used_labels:
        if not isinstance(item, str):
            continue
        match = _LABEL.match(item.strip())
        if not match:
            continue
        index = int(match.group(1)) - 1
        if 0 <= index < len(contexts):
            reference = _reference(contexts[index])
            if reference not in refs:
                refs.append(reference)

    answer = _normalize_text(str(raw.get("answer") or "").strip())
    if raw.get("insufficient") or not answer:
        return AnswerResult(
            answer=insufficient_message(org_name, document_names),
            insufficient=True,
            usage=usage,
        )
    if not refs:
        # The model answered without citing any retrieved chunk: not grounded.
        return AnswerResult(
            answer=insufficient_message(org_name, document_names),
            insufficient=True,
            usage=usage,
        )

    allowed_text = _normalize_text(context_block) + "\n" + _normalize_text(question) + "\n" + _normalize_text(decisions_block)
    unsupported = _numbers_supported(answer, allowed_text)
    if unsupported:
        log.info("answer contained unsupported numbers %s; retrying once", unsupported)
        retry_user = (
            user
            + "\n\nSTRICT: your previous answer contained values that are not in the context: "
            + ", ".join(unsupported)
            + ". Rewrite using only numbers present in CONTEXT / DECISION RESULTS / QUESTION."
        )
        try:
            raw_retry, usage_retry = await chat_json(
                system, retry_user, max_tokens=900, temperature=0.1
            )
            usage = usage_retry or usage
            retry_answer = str(raw_retry.get("answer") or "").strip()
            retry_labels = raw_retry.get("used_sources") or []
            retry_refs: list[dict] = []
            for item in retry_labels if isinstance(retry_labels, list) else []:
                if not isinstance(item, str):
                    continue
                match = _LABEL.match(item.strip())
                if not match:
                    continue
                index = int(match.group(1)) - 1
                if 0 <= index < len(contexts):
                    reference = _reference(contexts[index])
                    if reference not in retry_refs:
                        retry_refs.append(reference)
            if retry_answer and retry_refs and not _numbers_supported(
                retry_answer, allowed_text
            ):
                return AnswerResult(
                    answer=retry_answer,
                    references=retry_refs,
                    insufficient=False,
                    usage=usage,
                )
        except LLMError:
            pass

        fallback = _extractive(contexts)
        fallback.usage = usage
        return fallback

    return AnswerResult(
        answer=answer,
        references=refs,
        insufficient=False,
        usage=usage,
    )
