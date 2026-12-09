"""Deterministic slot inference around the LLM decomposition."""

from __future__ import annotations

import asyncio

from app.ai import decompose
from app.ai.decompose import _infer_slots


def test_final_year_is_mapped_to_year_four():
    slots = _infer_slots(
        "I'm a final-year student with CGPA 8.7. What can I get?",
        {"gpa": 8.7},
        "multi_condition_decision",
    )
    assert slots["year"] == 4


def test_ordinal_years_are_recognised():
    assert _infer_slots(
        "I'm a 3rd year CSE student with CGPA 8.4.", {}, "multi_condition_decision"
    )["year"] == 3
    assert _infer_slots(
        "I am in my second year and want to apply.", {}, "multi_condition_decision"
    )["year"] == 2
    assert _infer_slots(
        "I'm a first-year student.", {}, "multi_condition_decision"
    )["year"] == 1


def test_explicit_year_is_not_overwritten():
    slots = _infer_slots(
        "I'm a final-year student with CGPA 8.7.", {"year": 3}, "multi_condition_decision"
    )
    assert slots["year"] == 3


def test_policy_question_does_not_infer_the_askers_year():
    slots = _infer_slots(
        "What are the rules for first-year students?", {}, "policy"
    )
    assert "year" not in slots


def test_no_other_scholarship_becomes_an_empty_list():
    slots = _infer_slots(
        "I have no other scholarship and my CGPA is 8.7.",
        {"gpa": 8.7},
        "multi_condition_decision",
    )
    assert slots["existing_scholarships"] == []
    assert slots["gpa"] == 8.7


def test_inference_keeps_existing_scholarships_when_stated():
    slots = _infer_slots(
        "I already hold a sports top-up. Am I eligible?",
        {"existing_scholarships": ["sports_topup"]},
        "multi_condition_decision",
    )
    assert slots["existing_scholarships"] == ["sports_topup"]


def test_analyze_removes_slots_it_can_infer_from_missing_list(monkeypatch):
    raw = {
        "intent": "multi_condition_decision",
        "slots": {"gpa": 8.7, "family_income": 520000},
        "missing_slots": ["year"],
        "decisions": [],
    }

    async def fake_chat_json(*args, **kwargs):
        return raw, {}

    monkeypatch.setattr(decompose, "settings_llm_ready", lambda: True)
    monkeypatch.setattr(decompose, "chat_json", fake_chat_json)

    analysis = asyncio.run(
        decompose.analyze(
            "I'm a final-year student with CGPA 8.7. What can I get?",
            contexts=[],
            rules=[],
            org_name="Test",
        )
    )
    assert analysis.slots["year"] == 4
    assert "year" not in analysis.missing_slots
    assert analysis.intent == "multi_condition_decision"
