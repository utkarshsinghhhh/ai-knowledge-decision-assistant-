from __future__ import annotations

from .types import Combined, Decision


def _join(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def combine(decisions: list[Decision], missing_slots: list[str] | None = None) -> Combined:
    """Application logic that merges independent System-1 verdicts. No LLM here."""
    missing_slots = list(dict.fromkeys(missing_slots or []))

    booleans = [d for d in decisions if d.kind == "boolean"]
    scores = [d for d in decisions if d.kind == "score"]
    choices = [d for d in decisions if d.kind == "choice"]

    failed = [d for d in booleans if d.passed is False]
    unknown = [d for d in booleans if d.passed is None]
    errored = [d for d in decisions if d.error]

    score = None
    if scores:
        best = next((s for s in scores if s.score is not None), scores[0])
        score = {"value": best.score, "band": best.band, "rule_key": best.rule_key}

    category = None
    for choice in choices:
        value = choice.value
        if isinstance(value, str) and value not in ("", "none"):
            category = value
            break

    missing_rules = [d.label for d in decisions if d.missing]
    all_missing = list(dict.fromkeys(missing_slots + missing_rules))

    if not decisions:
        verdict = "informational"
        explanation = "This question did not require a structured decision."
    elif failed:
        verdict = "not_eligible"
        explanation = f"{len(booleans) - len(failed)} of {len(booleans)} conditions met. " \
                      f"Not met: {_join([d.label for d in failed])}."
    elif unknown or all_missing:
        verdict = "partially_eligible"
        explanation = "Some conditions could not be evaluated with the details provided: " \
                      f"{_join([d.label for d in unknown] + all_missing)}."
    elif score and score["band"] == "weak":
        verdict = "weak_support"
        explanation = "All hard conditions are met, but the policy support score is weak."
    else:
        verdict = "eligible"
        explanation = f"All {len(booleans)} conditions met." if booleans else "All required checks passed."

    if category:
        explanation += f" Applicable category: {category}."
    if score and score["value"] is not None:
        explanation += f" Support score: {score['value']:g}/100 ({score['band']})."
    if errored:
        explanation += f" {len(errored)} rule(s) could not be evaluated."

    return Combined(
        verdict=verdict,
        category=category,
        failed=[d.label for d in failed],
        missing=all_missing,
        score=score,
        explanation=explanation.strip(),
    )
