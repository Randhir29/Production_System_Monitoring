"""Validation of a setting value against its type and limits (agent.md 22.1). Pure."""

import re
from decimal import Decimal
from typing import Any

ABOVE_ZERO = frozenset(
    {"spares.high_usage_quantity", "spares.high_usage_value", "spares.high_usage_deviation_percent"}
)
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$")


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def validate_value(
    key: str,
    value_type: str,
    value: Any,
    min_value: Decimal | None,
    max_value: Decimal | None,
    allowed: list[str] | None,
) -> str | None:
    """Return None when the value is valid, else the reason. The caller handles None ("not set")."""

    def out_of_range(number: float) -> bool:
        return (min_value is not None and number < min_value) or (
            max_value is not None and number > max_value
        )

    if value_type == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            return "must be a whole number"
        if out_of_range(value):
            return f"must be between {min_value} and {max_value}"
    elif value_type == "decimal":
        if not _is_number(value):
            return "must be a number"
        if key in ABOVE_ZERO and value <= 0:
            return "must be above 0"
        if key not in ABOVE_ZERO and out_of_range(value):
            return f"must be between {min_value} and {max_value}"
    elif value_type == "boolean":
        if not isinstance(value, bool):
            return "must be true or false"
    elif value_type == "string":
        if not isinstance(value, str) or not value.strip():
            return "must be a non-empty text"
    elif value_type == "time":
        if not isinstance(value, str) or not _TIME.match(value):
            return "must be a time HH:MM or HH:MM:SS"
    elif value_type == "enum":
        if value not in (allowed or []):
            return "must be one of " + ", ".join(allowed or [])
    elif value_type == "json":
        if not isinstance(value, list) or not value or not all(_is_number(v) for v in value):
            return "must be a non-empty list of numbers"
        if any(out_of_range(v) for v in value):
            return f"each entry must be between {min_value} and {max_value}"
    return None
