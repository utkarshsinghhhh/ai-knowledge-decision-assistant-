from __future__ import annotations

import re

INTENTS = (
    "direct_fact",
    "policy",
    "procedure",
    "comparison",
    "multi_condition_decision",
    "unknown",
)

_PROCEDURE = re.compile(
    r"\b(how (do|can|should) i|how to|procedure|steps?|apply|application process|form)\b", re.I
)
_COMPARISON = re.compile(r"\b(vs\.?|versus|compare|comparison|difference between|better than)\b", re.I)
_DECISION = re.compile(
    r"\b(eligib\w*|qualif\w*|can i get|am i (allowed|eligible)|do i qualify|should i apply|which scholarship)\b",
    re.I,
)
_POLICY = re.compile(
    r"\b(policy|rule|allowed|permitted|penalt\w*|fine|what happens if|consequence|regulation)\b", re.I
)
_FACT = re.compile(
    r"^\s*(what|when|where|who|which|how many|how much|list|tell me)\b", re.I
)


def classify(question: str) -> str:
    """Deterministic intent classifier — used as a fallback and cross-check."""
    text = question.strip()
    has_numbers = bool(re.search(r"\d", text))
    if _PROCEDURE.search(text):
        return "procedure"
    if _COMPARISON.search(text):
        return "comparison"
    if _DECISION.search(text) and (has_numbers or re.search(r"\b(my|i'm|i am)\b", text, re.I)):
        return "multi_condition_decision"
    if _POLICY.search(text):
        return "policy"
    if _FACT.search(text):
        return "direct_fact"
    if _DECISION.search(text):
        return "multi_condition_decision"
    return "unknown"
