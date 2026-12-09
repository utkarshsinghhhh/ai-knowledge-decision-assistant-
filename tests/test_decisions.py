"""Deterministic System-1 decision engines.

The LLM never decides eligibility. It only extracts slots; these engines and the
combiner produce the verdict. That makes the behaviour unit-testable without a
network call, which is what this module does.
"""

from __future__ import annotations

from app.decisions import combiner, engine
from app.decisions.boolean_engine import evaluate as evaluate_boolean
from app.decisions.choice_engine import evaluate as evaluate_choice
from app.decisions.score_engine import band_for
from app.decisions.score_engine import evaluate as evaluate_score
from app.decisions.types import Decision, Rule


def run_all(conn, org_id: str, slots: dict) -> tuple[list[Rule], list[Decision], object]:
    rules = engine.load_rules(conn, org_id)
    decisions = [engine.run(rule, slots) for rule in rules]
    return rules, decisions, combiner.combine(decisions, [])


def test_boolean_engine_pass_fail_and_missing():
    rule = Rule(
        rule_key="gpa_min",
        kind="boolean",
        label="CGPA of 8.0 or above",
        config={"conditions": [
            {"field": "gpa", "op": ">=", "value": 8.0},
            {"field": "year", "op": ">=", "value": 2},
        ]},
    )

    passed = evaluate_boolean(rule, {"gpa": 8.4, "year": 3})
    assert passed.passed is True
    assert passed.value is True
    assert passed.missing is False

    failed = evaluate_boolean(rule, {"gpa": 7.9, "year": 3})
    assert failed.passed is False
    assert "gpa 7.9 >= 8" in failed.explanation
    assert failed.explanation.endswith("→ not met")

    missing = evaluate_boolean(rule, {"gpa": 8.4})
    assert missing.passed is None
    assert missing.missing is True
    assert "needs more information" in missing.explanation


def test_boolean_engine_supports_list_membership():
    rule = Rule(
        rule_key="no_full",
        kind="boolean",
        label="No other full-tuition scholarship",
        config={
            "field": "existing_scholarships",
            "op": "not_in",
            "value": ["full_tuition", "full"],
        },
    )
    assert evaluate_boolean(rule, {"existing_scholarships": ["sports_topup"]}).passed is True
    assert evaluate_boolean(rule, {"existing_scholarships": ["full_tuition"]}).passed is False


def test_choice_engine_uses_priority_order():
    rule = Rule(
        rule_key="category",
        kind="choice",
        label="Category",
        config={
            "options": [
                {"value": "merit", "requires": [{"field": "gpa", "op": ">=", "value": 8.0}]},
                {"value": "need", "requires": [
                    {"field": "income", "op": "<=", "value": 600000}
                ]},
            ]
        },
    )

    both = evaluate_choice(rule, {"gpa": 8.5, "income": 400000})
    assert both.value == "merit"
    assert both.passed is True

    only_need = evaluate_choice(rule, {"gpa": 7.0, "income": 400000})
    assert only_need.value == "need"

    unknown = evaluate_choice(rule, {"gpa": 7.0})
    assert unknown.missing is True
    assert unknown.value is None

    none = evaluate_choice(rule, {"gpa": 7.0, "income": 900000})
    assert none.passed is False
    assert none.value == "none"


def test_score_engine_bands():
    assert band_for(75) == "strong"
    assert band_for(74.9) == "moderate"
    assert band_for(50) == "moderate"
    assert band_for(49.9) == "weak"

    rule = Rule(
        rule_key="support",
        kind="score",
        label="Support",
        config={"factors": [{"field": "gpa", "weight": 1.0, "scale": [6.0, 8.5]}]},
    )
    strong = evaluate_score(rule, {"gpa": 8.4})
    assert strong.score == 96.0
    assert strong.band == "strong"
    assert strong.passed is True

    moderate = evaluate_score(rule, {"gpa": 7.5})
    assert moderate.score == 60.0
    assert moderate.band == "moderate"

    weak = evaluate_score(rule, {"gpa": 6.5})
    assert weak.score == 20.0
    assert weak.band == "weak"
    assert weak.passed is False


def test_score_engine_uses_defaults_and_refuses_when_mostly_missing():
    rule = Rule(
        rule_key="support",
        kind="score",
        label="Support",
        config={
            "factors": [
                {"field": "gpa", "weight": 0.6, "scale": [6.0, 8.5]},
                {
                    "field": "attendance_pct",
                    "weight": 0.4,
                    "scale": [50, 100],
                    "default": 75,
                },
            ]
        },
    )
    result = evaluate_score(rule, {"gpa": 8.4})
    assert result.score is not None
    assert result.missing is False  # the default counts as a supplied value

    unknown = evaluate_score(rule, {"attendance_pct": 80})
    assert unknown.score is None
    assert unknown.band == "unknown"
    assert unknown.missing is True


def test_combiner_merges_independent_verdicts():
    eligible = combiner.combine(
        [
            Decision("a", "boolean", "A", passed=True),
            Decision("b", "boolean", "B", passed=True),
            Decision("c", "choice", "Category", value="merit", passed=True),
            Decision("d", "score", "Support", score=80.0, band="strong"),
        ]
    )
    assert eligible.verdict == "eligible"
    assert eligible.category == "merit"
    assert eligible.score == {"value": 80.0, "band": "strong", "rule_key": "d"}
    assert "Support score: 80/100 (strong)" in eligible.explanation

    failed = combiner.combine(
        [
            Decision("a", "boolean", "CGPA of 8.0 or above", passed=False),
            Decision("b", "boolean", "Second year or above", passed=True),
        ]
    )
    assert failed.verdict == "not_eligible"
    assert failed.failed == ["CGPA of 8.0 or above"]
    assert "1 of 2 conditions met" in failed.explanation

    partial = combiner.combine(
        [Decision("a", "boolean", "A", passed=None, missing=True)],
        missing_slots=["gpa"],
    )
    assert partial.verdict == "partially_eligible"
    assert "A" in partial.missing
    assert "gpa" in partial.missing

    weak = combiner.combine(
        [
            Decision("a", "boolean", "A", passed=True),
            Decision("b", "score", "Support", score=40.0, band="weak"),
        ]
    )
    assert weak.verdict == "weak_support"

    informational = combiner.combine([])
    assert informational.verdict == "informational"


def test_northfield_q6_third_year_merit_is_eligible(make_org, seed_rules, conn):
    org = make_org("Northfield")
    seed_rules(org["id"], "northfield")
    _, decisions, combined = run_all(
        conn,
        org["id"],
        {
            "gpa": 8.4,
            "year": 3,
            "attendance_pct": 82,
            "existing_scholarships": ["sports_topup"],
        },
    )
    assert combined.verdict == "eligible"
    assert combined.category == "merit"
    assert combined.score["band"] == "strong"
    assert combined.score["value"] == 75.8
    assert not combined.failed


def test_northfield_q7_first_year_is_not_eligible(make_org, seed_rules, conn):
    org = make_org("Northfield")
    seed_rules(org["id"], "northfield")
    _, decisions, combined = run_all(
        conn, org["id"], {"gpa": 8.9, "year": 1, "attendance_pct": 90}
    )
    assert combined.verdict == "not_eligible"
    assert any("Second year" in label for label in combined.failed)
    # The year check must be the only failed boolean.
    failed_booleans = [d for d in decisions if d.kind == "boolean" and d.passed is False]
    assert [d.rule_key for d in failed_booleans] == ["merit_year_min"]


def test_northfield_q8_need_based_support_is_moderate(make_org, seed_rules, conn):
    org = make_org("Northfield")
    seed_rules(org["id"], "northfield")
    _, _, combined = run_all(
        conn,
        org["id"],
        {
            "gpa": 7.9,
            "year": 2,
            "attendance_pct": 68,
            "family_income": 550000,
        },
    )
    assert combined.verdict == "not_eligible"
    assert combined.category == "need_based"
    assert combined.score["band"] == "moderate"
    assert combined.score["value"] == 60.2


def test_crescent_q12_mcm_is_eligible(make_org, seed_rules, conn):
    org = make_org("Crescent")
    seed_rules(org["id"], "crescent")
    _, _, combined = run_all(
        conn,
        org["id"],
        {
            "gpa": 8.7,
            "year": 4,
            "family_income": 520000,
            "existing_scholarships": [],
        },
    )
    assert combined.verdict == "eligible"
    assert combined.category == "mcm"
    assert combined.score["band"] == "strong"
    assert combined.score["value"] == 79.7


def test_same_inputs_produce_different_verdicts_per_org(make_org, seed_rules, conn):
    northfield = make_org("Northfield")
    crescent = make_org("Crescent")
    seed_rules(northfield["id"], "northfield")
    seed_rules(crescent["id"], "crescent")

    slots = {
        "gpa": 8.4,
        "year": 3,
        "attendance_pct": 82,
        "family_income": 520000,
        "existing_scholarships": [],
    }
    _, _, nu = run_all(conn, northfield["id"], slots)
    _, _, cit = run_all(conn, crescent["id"], slots)

    assert nu.verdict == "eligible"
    assert nu.category == "merit"
    assert cit.verdict == "not_eligible"
    assert any("Final year" in label for label in cit.failed)


def test_rule_sources_include_document_and_page(make_org, add_chunks, seed_rules, conn):
    org = make_org("Northfield")
    document_id = add_chunks(
        org["id"],
        "Scholarship_Rules_2026.pdf",
        [(1, "Northfield merit scholarship policy text for source attribution.")],
    )
    seed_rules(
        org["id"],
        "northfield",
        {"Scholarship_Rules_2026.pdf": document_id},
    )

    rules = engine.load_rules(conn, org["id"])
    assert rules
    assert {rule.source for rule in rules} == {"Scholarship_Rules_2026.pdf — Page 1"}
