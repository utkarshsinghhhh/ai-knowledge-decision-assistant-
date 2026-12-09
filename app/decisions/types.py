from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Rule:
    rule_key: str
    kind: str
    label: str
    config: dict[str, Any]
    source_document_id: str | None = None
    source_page: int | None = None
    source_filename: str | None = None

    @property
    def source(self) -> str | None:
        if self.source_filename and self.source_page:
            return f"{self.source_filename} — Page {self.source_page}"
        return self.source_filename


@dataclass
class Decision:
    rule_key: str
    kind: str
    label: str
    passed: bool | None = None
    value: Any = None
    score: float | None = None
    band: str | None = None
    explanation: str = ""
    missing: bool = False
    error: str | None = None
    source: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule_key": self.rule_key,
            "kind": self.kind,
            "label": self.label,
            "passed": self.passed,
            "value": self.value,
            "score": self.score,
            "band": self.band,
            "explanation": self.explanation,
            "missing": self.missing,
            "error": self.error,
            "source": self.source,
        }


@dataclass
class Combined:
    verdict: str
    category: str | None = None
    failed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    score: dict[str, Any] | None = None
    explanation: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "category": self.category,
            "failed": self.failed,
            "missing": self.missing,
            "score": self.score,
            "explanation": self.explanation,
        }
