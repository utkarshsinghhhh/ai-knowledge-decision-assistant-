from __future__ import annotations

from typing import Any

from .types import Decision, Rule
from .values import compare, format_value


def evaluate(rule: Rule, slots: dict[str, Any]) -> Decision:
    """Pick the highest-priority option whose requirements are all satisfied.

    Option order is priority order (first = highest). A requirement that cannot
    be evaluated because a slot is missing makes that option ineligible and is
    reported back so the answer can ask for the missing detail.
    """
    options: list[dict[str, Any]] = list(rule.config.get("options", []))
    if not options:
        return Decision(
            rule_key=rule.rule_key,
            kind="choice",
            label=rule.label,
            value="none",
            explanation="No options configured.",
            error="no_options",
            source=rule.source,
        )

    missing: set[str] = set()
    rejected: list[str] = []

    for index, option in enumerate(options):
        value = option.get("value", f"option_{index + 1}")
        requires = option.get("requires", []) or []
        unmet: list[str] = []
        unknown: list[str] = []

        for condition in requires:
            field_name = condition.get("field", "")
            actual = slots.get(field_name)
            if actual is None:
                unknown.append(field_name)
                continue
            op = condition.get("op", "==")
            expected = condition.get("value")
            result = compare(actual, op, expected)
            if result is False:
                unmet.append(f"{field_name} {format_value(actual)} {op} {format_value(expected)}")

        if not unmet and not unknown:
            detail = ", ".join(
                f"{c.get('field')}={format_value(slots.get(c.get('field')))}"
                for c in requires
            ) or "no conditions"
            return Decision(
                rule_key=rule.rule_key,
                kind="choice",
                label=rule.label,
                passed=True,
                value=value,
                explanation=f"Chose '{value}' (priority {index + 1}) — {detail}.",
                source=rule.source,
            )

        if unknown:
            missing.update(unknown)
        if unmet:
            rejected.append(f"{value}: " + "; ".join(unmet))

    if missing:
        return Decision(
            rule_key=rule.rule_key,
            kind="choice",
            label=rule.label,
            passed=None,
            value=None,
            missing=True,
            explanation=(
                "No option can be confirmed yet; missing " + ", ".join(sorted(missing)) + "."
                + (" Rejected → " + " | ".join(rejected) if rejected else "")
            ),
            source=rule.source,
        )

    return Decision(
        rule_key=rule.rule_key,
        kind="choice",
        label=rule.label,
        passed=False,
        value="none",
        explanation="No option matched. " + ("Rejected → " + " | ".join(rejected) if rejected else ""),
        source=rule.source,
    )
