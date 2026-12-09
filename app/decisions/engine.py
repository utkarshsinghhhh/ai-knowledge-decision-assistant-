from __future__ import annotations

import json
import sqlite3

from .types import Decision, Rule

from . import boolean_engine, choice_engine, score_engine

ENGINES = {
    "boolean": boolean_engine.evaluate,
    "choice": choice_engine.evaluate,
    "score": score_engine.evaluate,
}


def run(rule: Rule, slots: dict) -> Decision:
    """Run one rule. A failure is contained to this rule only."""
    engine = ENGINES.get(rule.kind)
    if engine is None:
        return Decision(
            rule_key=rule.rule_key,
            kind=rule.kind,
            label=rule.label,
            error="unknown_kind",
            explanation=f"Unsupported rule kind: {rule.kind}",
            source=rule.source,
        )
    try:
        return engine(rule, slots)
    except Exception as exc:  # pragma: no cover - defensive
        return Decision(
            rule_key=rule.rule_key,
            kind=rule.kind,
            label=rule.label,
            error=f"{type(exc).__name__}: {exc}",
            explanation="This rule could not be evaluated.",
            source=rule.source,
        )


def load_rules(conn: sqlite3.Connection, org_id: str) -> list[Rule]:
    rows = conn.execute(
        """
        SELECT r.*, d.filename AS source_filename
        FROM policy_rules r
        LEFT JOIN documents d ON d.id = r.source_document_id
        WHERE r.org_id = ? AND r.active = 1
        ORDER BY r.kind, r.rule_key
        """,
        (org_id,),
    ).fetchall()

    rules: list[Rule] = []
    for row in rows:
        try:
            config = json.loads(row["config_json"])
        except (TypeError, ValueError):
            continue
        rules.append(
            Rule(
                rule_key=row["rule_key"],
                kind=row["kind"],
                label=row["label"],
                config=config,
                source_document_id=row["source_document_id"],
                source_page=row["source_page"],
                source_filename=row["source_filename"],
            )
        )
    return rules
