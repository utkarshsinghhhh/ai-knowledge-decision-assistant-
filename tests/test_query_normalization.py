"""Deterministic query normalization (typos, run-together words)."""

from __future__ import annotations

from app.retrieval import service
from app.retrieval.normalize import normalize

VOCAB = frozenset(
    {
        "minimum",
        "criteria",
        "merit",
        "scholarship",
        "scholarships",
        "gpa",
        "year",
        "student",
        "apply",
        "fee",
        "refund",
        "percentage",
        "july",
    }
)


def test_run_together_words_are_split():
    assert normalize("what is the minimumcriteria", VOCAB) == (
        "what is the minimum criteria"
    )


def test_misspelled_word_is_corrected():
    assert normalize("what is the scoholrship criteria", VOCAB) == (
        "what is the scholarship criteria"
    )


def test_run_together_words_with_a_typo():
    assert normalize("whats the merit scholorshipcriteria", VOCAB) == (
        "whats the merit scholarship criteria"
    )


def test_short_real_words_are_not_corrected():
    # "last" is a real word; the earlier fuzzy pass rewrote it to "least".
    assert normalize("can last year student apply", VOCAB) == (
        "can last year student apply"
    )


def test_numbers_and_unknown_words_are_preserved():
    normalized = normalize(
        "what is the fee refund percentage after 31 July in japan", VOCAB
    )
    assert "31" in normalized
    assert "japan" in normalized


def test_original_word_is_kept_when_nothing_matches():
    assert normalize("admiission", VOCAB) == "admiission"


def test_concatenated_question_now_passes_the_evidence_gate(make_org, add_chunks, conn):
    org = make_org("Normalization Org")
    add_chunks(
        org["id"],
        "Scholarship_Policy.pdf",
        [
            (
                2,
                "Merit Scholarship. Minimum criteria: a cumulative GPA of 3.50 "
                "or higher and enrolment in Year 2, Year 3, or Year 4.",
            )
        ],
    )

    result = service.search(conn, org["id"], "what is the minimumcriteria")

    assert result.normalized_question == "what is the minimum criteria"
    assert service.has_evidence(result)
    assert result.contexts[0].filename == "Scholarship_Policy.pdf"
