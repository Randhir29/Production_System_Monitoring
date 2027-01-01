import pytest

from app.core.rounding import php_round


# Expected values worked out by hand: half goes away from zero (PHP round), unlike Python round().
@pytest.mark.parametrize(
    ("value", "digits", "expected"),
    [
        (0.5, 0, 1.0),
        (1.5, 0, 2.0),
        (2.5, 0, 3.0),
        (-0.5, 0, -1.0),
        (-2.5, 0, -3.0),
        (2.675, 2, 2.68),
        (1.005, 2, 1.01),
        (1234.5678, 2, 1234.57),
        (0.1 + 0.2, 1, 0.3),
        (0.0, 2, 0.0),
    ],
)
def test_php_round(value: float, digits: int, expected: float) -> None:
    assert php_round(value, digits) == expected


def test_python_round_differs() -> None:
    assert round(2.5) == 2  # banker's rounding: this is why php_round exists
    assert php_round(2.5) == 3
