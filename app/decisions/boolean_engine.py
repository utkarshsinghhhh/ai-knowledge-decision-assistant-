from __future__ import annotations

from typing import Any

from .types import Decision, Rule
from .values import compare, format_value


def _conditions(config: dict[str, Any]) -> list[dict[str, Any]]:
    if "conditions" in config:
        return list(config["conditions"])
    return [config]


def evaluate(rule: Rule, slots: dict[str, Any]) -> Decision:
    """Deterministic boolean rule evaluation: all conditions must hold."""
    config = rule.config
    conditions = _conditions(config)

    missing_fields: list[str] = []
    parts: list[str] = []
    failed: list[str] = []

    for condition in conditions:
        field_name = condition.get("field", "")
        op = condition.get("op", ">=")
        expected = condition.get("value")
        actual = slots.get(field_name)

        if actual is None:
            missing_fields.append(field_name)
            parts.append(f"{field_name} = not provided")
            continue

        result = compare(actual, op, expected)
        if result is None:
            return Decision(
                rule_key=rule.rule_key,
                kind="boolean",
                label=rule.label,
                passed=None,
                explanation=f"Could not compare {field_name}={format_value(actual)} with {format_value(expected)}.",
                error="type_mismatch",
                source=rule.source,
            )

        symbol = {"not_in": "not in", "in": "in"}.get(op, op)
        parts.append(f"{field_name} {format_value(actual)} {symbol} {format_value(expected)}")
        if not result:
            failed.append(field_name)

    if missing_fields:
        return Decision(
            rule_key=rule.rule_key,
            kind="boolean",
            label=rule.label,
            passed=None,
            missing=True,
            explanation=" | ".join(parts) + " → needs more information",
            source=rule.source,
        )

    passed = not failed
    return Decision(
        rule_key=rule.rule_key,
        kind="boolean",
        label=rule.label,
        passed=passed,
        value=passed,
        explanation=" | ".join(parts) + (" → met" if passed else " → not met"),
        source=rule.source,
    )
