from __future__ import annotations

from typing import Any

from .types import Decision, Rule
from .values import to_number


def _normalize(value: float, scale: list[float], invert: bool) -> float:
    low, high = float(scale[0]), float(scale[1])
    if high == low:
        return 0.5
    ratio = (value - low) / (high - low)
    ratio = min(1.0, max(0.0, ratio))
    return 1.0 - ratio if invert else ratio


def band_for(score: float) -> str:
    if score >= 75:
        return "strong"
    if score >= 50:
        return "moderate"
    return "weak"


def evaluate(rule: Rule, slots: dict[str, Any]) -> Decision:
    """Weighted, normalized 0-100 support score — deterministic, no model call."""
    factors: list[dict[str, Any]] = list(rule.config.get("factors", []))
    if not factors:
        return Decision(
            rule_key=rule.rule_key,
            kind="score",
            label=rule.label,
            score=None,
            band="unknown",
            explanation="No score factors configured.",
            source=rule.source,
        )

    total_weight = 0.0
    weighted = 0.0
    missing: list[str] = []
    missing_weight = 0.0
    parts: list[str] = []

    for factor in factors:
        field_name = factor.get("field", "")
        weight = float(factor.get("weight", 1.0))
        total_weight += weight

        value = to_number(slots.get(field_name))
        if value is None:
            if "default" in factor:
                value = float(factor["default"])
            else:
                missing.append(field_name)
                missing_weight += weight
                parts.append(f"{field_name}=missing")
                continue

        normalized = _normalize(value, factor.get("scale", [0, 1]), bool(factor.get("invert")))
        weighted += weight * normalized
        parts.append(f"{field_name}={value:g}→{normalized * 100:.0f}%")

    if total_weight == 0 or (missing_weight / total_weight) > 0.5:
        return Decision(
            rule_key=rule.rule_key,
            kind="score",
            label=rule.label,
            passed=None,
            score=None,
            band="unknown",
            missing=bool(missing),
            explanation="Not enough information to score. Missing: " + ", ".join(missing),
            source=rule.source,
        )

    score = round((weighted / total_weight) * 100, 1)
    band = band_for(score)
    return Decision(
        rule_key=rule.rule_key,
        kind="score",
        label=rule.label,
        passed=band in ("strong", "moderate"),
        value=score,
        score=score,
        band=band,
        missing=bool(missing),
        explanation=f"Score {score:g}/100 ({band}) — " + ", ".join(parts),
        source=rule.source,
    )
