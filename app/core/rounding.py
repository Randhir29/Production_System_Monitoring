"""Business rounding (agent.md section 8, rule 10): half away from zero, as PHP round()."""

from decimal import ROUND_HALF_UP, Decimal


def php_round(value: float | Decimal, digits: int = 0) -> float:
    """Round half away from zero. The decimal text of a float is used, so 2.675 gives 2.68 at 2 digits."""
    dec = value if isinstance(value, Decimal) else Decimal(repr(value))
    quantum = Decimal(1).scaleb(-digits)
    return float(dec.quantize(quantum, rounding=ROUND_HALF_UP))
