from __future__ import annotations

from typing import Any


def to_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = (
            value.strip()
            .lower()
            .replace(",", "")
            .replace("₹", "")
            .replace("rs.", "")
            .replace("lakh", "e5")
            .replace("lac", "e5")
            .replace("%", "")
        )
        try:
            if cleaned.endswith("e5"):
                return float(cleaned[:-2].strip()) * 100_000
            return float(cleaned)
        except ValueError:
            return None
    return None


def as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [p.strip().lower() for p in value.replace("/", ",").split(",") if p.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(v).strip().lower() for v in value if str(v).strip()]
    return [str(value).strip().lower()]


def _cmp(left: float, op: str, right: float) -> bool:
    if op in (">=", "gte"):
        return left >= right
    if op in (">", "gt"):
        return left > right
    if op in ("<=", "lte"):
        return left <= right
    if op in ("<", "lt"):
        return left < right
    if op in ("==", "=", "eq"):
        return left == right
    if op in ("!=", "ne"):
        return left != right
    raise ValueError(f"Unsupported operator: {op}")


def compare(left: Any, op: str, right: Any) -> bool | None:
    """Compare two slot values. Returns None when types cannot be compared."""
    if op in ("in", "not_in"):
        haystack = as_list(left)
        needles = as_list(right)
        hit = any(n in haystack for n in needles)
        return hit if op == "in" else not hit

    if op == "contains":
        return str(right).lower() in str(left).lower()

    if op == "exists":
        return left is not None

    if isinstance(right, (list, tuple)):
        return op in ("in", "not_in") and compare(left, op, list(right))

    left_number = to_number(left)
    right_number = to_number(right)
    if left_number is not None and right_number is not None:
        return _cmp(left_number, op, right_number)

    left_text = str(left).strip().lower()
    right_text = str(right).strip().lower()
    if op in ("==", "=", "eq"):
        return left_text == right_text
    if op in ("!=", "ne"):
        return left_text != right_text
    return None


def format_value(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) if value else "none"
    return str(value)
