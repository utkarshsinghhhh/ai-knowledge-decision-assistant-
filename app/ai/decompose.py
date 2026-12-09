from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from ..decisions import classifier
from ..decisions.values import as_list, to_number
from ..retrieval.service import ContextChunk, label
from . import prompts
from .groq_client import LLMError, chat_json

log = logging.getLogger(__name__)

INTENTS = {
    "direct_fact",
    "policy",
    "procedure",
    "comparison",
    "multi_condition_decision",
    "unknown",
}

INTENT_ALIASES = {
    "factual": "direct_fact",
    "fact": "direct_fact",
    "information": "direct_fact",
    "eligibility": "multi_condition_decision",
    "decision": "multi_condition_decision",
    "qualification": "multi_condition_decision",
    "procedural": "procedure",
    "process": "procedure",
    "classify": "policy",
    "classification": "policy",
}

SCHOLARSHIP_SYNONYMS = {
    "sport": "sports",
    "sports scholarship": "sports",
    "athletic": "sports",
    "sports top up": "sports_topup",
    "sports top-up": "sports_topup",
    "full": "full_tuition",
    "full tuition": "full_tuition",
    "full scholarship": "full_tuition",
    "state level": "sports_state",
    "national level": "sports_national",
    "girl student merit": "girl_student_merit",
    "merit scholarship": "merit",
}


@dataclass
class Analysis:
    intent: str
    classifier_intent: str
    slots: dict[str, Any] = field(default_factory=dict)
    decision_keys: list[str] = field(default_factory=list)
    missing_slots: list[str] = field(default_factory=list)
    degraded: bool = False
    error: str | None = None
    usage: dict = field(default_factory=dict)


def _clean_slots(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, Any] = {}

    def number(key: str, low: float, high: float, integer: bool = False) -> None:
        value = to_number(raw.get(key))
        if value is None:
            return
        value = min(high, max(low, value))
        cleaned[key] = int(round(value)) if integer else float(value)

    number("gpa", 0.0, 10.0)
    number("year", 1, 8, integer=True)
    number("attendance_pct", 0.0, 100.0)
    number("family_income", 0.0, 100_000_000.0)
    number("combined_aid_pct", 0.0, 100.0)
    number("extracurricular", 0.0, 10.0)
    number("financial_need", 0.0, 10.0)

    if raw.get("existing_scholarships") is not None:
        items = []
        for item in as_list(raw.get("existing_scholarships")):
            key = item.replace("_", " ").strip()
            items.append(SCHOLARSHIP_SYNONYMS.get(key, key.replace(" ", "_")))
        cleaned["existing_scholarships"] = list(dict.fromkeys(items))

    if raw.get("gender") is not None:
        gender = str(raw["gender"]).strip().lower()
        if gender in ("female", "male", "other"):
            cleaned["gender"] = gender

    if raw.get("emergency") is not None:
        cleaned["emergency"] = bool(raw["emergency"])

    if raw.get("program") is not None:
        text = str(raw["program"]).strip()
        if text:
            cleaned["program"] = text[:60]

    return cleaned


_YEAR_WORDS = (
    (r"\b(?:final|fourth|4th)[\s-]*year\b", 4),
    (r"\b(?:third|3rd)[\s-]*year\b", 3),
    (r"\b(?:second|2nd)[\s-]*year\b", 2),
    (r"\b(?:first|1st)[\s-]*year\b|\bfresher\b", 1),
)
_PERSONAL = re.compile(r"\b(i|i'm|i am|my|me)\b", re.I)
_NO_SCHOLARSHIP = re.compile(r"\bno (?:other )?scholarship", re.I)


def _infer_slots(question: str, slots: dict[str, Any], classifier_intent: str) -> dict[str, Any]:
    """Fill slots the model missed from explicit wording in a personal question.

    The LLM is good at prose ("final-year student") but may not map it to the
    rule field. Deterministic inference keeps the decision pipeline reliable.
    Only personal questions are inferred; a policy question like "what are the
    rules for first-year students?" must not be treated as the asker's year.
    """
    personal = classifier_intent == "multi_condition_decision" or bool(
        _PERSONAL.search(question)
    )
    if not personal:
        return slots

    inferred = dict(slots)
    if "year" not in inferred:
        for pattern, value in _YEAR_WORDS:
            if re.search(pattern, question, re.I):
                # Final year maps to 4, the length of the demo B.Tech programmes.
                inferred["year"] = value
                break
    if "existing_scholarships" not in inferred and _NO_SCHOLARSHIP.search(question):
        inferred["existing_scholarships"] = []
    return inferred


def _required_fields(rule) -> list[str]:
    fields: list[str] = []
    if rule.kind == "boolean":
        conditions = rule.config.get("conditions") or [rule.config]
        fields = [c.get("field", "") for c in conditions]
    elif rule.kind == "score":
        fields = [f.get("field", "") for f in rule.config.get("factors", []) if "default" not in f]
    return [f for f in fields if f]


def _rules_block(rules) -> str:
    lines = []
    for rule in rules:
        fields = _required_fields(rule)
        requirement = f" fields: {', '.join(fields)}" if fields else ""
        lines.append(f"- {rule.rule_key} ({rule.kind}) {rule.label}.{requirement}")
    return "\n".join(lines)


def _context_block(contexts: list[ContextChunk]) -> str:
    return "\n\n".join(
        f"[{label(i)}] {c.filename} — Page {c.page}\n{c.content}" for i, c in enumerate(contexts)
    )


async def analyze(
    question: str,
    contexts: list[ContextChunk],
    rules,
    org_name: str,
) -> Analysis:
    classifier_intent = classifier.classify(question)
    rules_by_key = {r.rule_key: r for r in rules}

    if not settings_llm_ready():
        return Analysis(
            intent=classifier_intent,
            classifier_intent=classifier_intent,
            missing_slots=[],
            degraded=True,
            error="llm_not_configured",
        )

    try:
        raw, usage = await chat_json(
            prompts.DECOMPOSE_SYSTEM.format(org_name=org_name),
            prompts.DECOMPOSE_USER.format(
                context=_context_block(contexts),
                rules=_rules_block(rules),
                question=question,
            ),
            max_tokens=1000,
            temperature=0.1,
        )
    except LLMError as exc:
        log.warning("decompose failed: %s", exc)
        return Analysis(
            intent=classifier_intent,
            classifier_intent=classifier_intent,
            degraded=True,
            error=str(exc),
        )

    intent = str(raw.get("intent", "")).strip().lower()
    intent = INTENT_ALIASES.get(intent, intent)
    if intent not in INTENTS:
        intent = classifier_intent
    # Deterministic cross-check: an explicit personal eligibility question is a
    # structured decision even if the model labelled it as generic policy.
    if classifier_intent == "multi_condition_decision" and intent != "multi_condition_decision":
        intent = "multi_condition_decision"

    slots = _infer_slots(question, _clean_slots(raw.get("slots")), classifier_intent)

    requested = raw.get("decisions") or []
    if not isinstance(requested, list):
        requested = []
    decision_keys: list[str] = []
    for key in requested:
        if not isinstance(key, str):
            continue
        key = key.strip()
        if key in rules_by_key and key not in decision_keys:
            decision_keys.append(key)
    decision_keys = decision_keys[:8]

    known_fields = {
        "gpa", "year", "attendance_pct", "family_income", "existing_scholarships",
        "combined_aid_pct", "extracurricular", "financial_need", "gender", "emergency", "program",
    }
    missing = {
        str(f).strip()
        for f in (raw.get("missing_slots") or [])
        if isinstance(f, str) and str(f).strip() in known_fields
    }
    # A slot inferred from the question or resolved by normalization is no
    # longer missing, even if the model listed it.
    missing -= set(slots)
    for key in decision_keys:
        for field_name in _required_fields(rules_by_key[key]):
            if field_name not in slots:
                missing.add(field_name)

    return Analysis(
        intent=intent,
        classifier_intent=classifier_intent,
        slots=slots,
        decision_keys=decision_keys,
        missing_slots=sorted(missing),
        usage=usage,
    )


def settings_llm_ready() -> bool:
    from ..config import settings

    return settings.llm_enabled
