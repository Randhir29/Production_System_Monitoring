"""IST helpers. Plant times are naive IST; system times are timezone-aware UTC."""

from datetime import UTC, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), name="IST")


def utcnow() -> datetime:
    return datetime.now(UTC)


def now_ist() -> datetime:
    return datetime.now(IST)


def to_ist(value: datetime) -> datetime:
    """Convert an aware datetime to IST. A naive value is taken to be UTC."""
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(IST)
