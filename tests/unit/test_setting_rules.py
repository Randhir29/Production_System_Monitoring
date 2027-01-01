from decimal import Decimal

from app.modules.settings.rules import validate_value

D = Decimal


def test_integer_limits_are_inclusive() -> None:
    def check(v: object) -> str | None:
        return validate_value("sync.interval_seconds", "integer", v, D(10), D(3600), None)

    assert check(10) is None and check(3600) is None
    assert check(9) is not None and check(3601) is not None
    assert check(10.5) is not None and check("10") is not None and check(True) is not None


def test_decimal_above_zero() -> None:
    def check(v: object) -> str | None:
        return validate_value("spares.high_usage_value", "decimal", v, D(0), None, None)

    assert check(0.01) is None and check(5) is None
    assert check(0) is not None and check(-1) is not None


def test_boolean_string_time_enum() -> None:
    assert validate_value("k", "boolean", True, None, None, None) is None
    assert validate_value("k", "boolean", 1, None, None, None) is not None
    assert validate_value("k", "string", "Mysore", None, None, None) is None
    assert validate_value("k", "string", "  ", None, None, None) is not None
    for good in ("00:00", "23:59", "07:30:15"):
        assert validate_value("k", "time", good, None, None, None) is None
    for bad in ("24:00", "7:30", "12:60", 730):
        assert validate_value("k", "time", bad, None, None, None) is not None
    allowed = ["shift", "hour"]
    assert validate_value("k", "enum", "hour", None, None, allowed) is None
    assert validate_value("k", "enum", "day", None, None, allowed) is not None


def test_percent_lists() -> None:
    def check(v: object) -> str | None:
        return validate_value("spares.high_usage_warning_percents", "json", v, D(1), D(99), None)

    assert check([50, 80]) is None
    assert check([1, 99]) is None
    assert check([]) is not None and check([0]) is not None and check([100]) is not None
    assert check("50") is not None and check([50, "x"]) is not None
