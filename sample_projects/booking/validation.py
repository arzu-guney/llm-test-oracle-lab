"""Booking intervals for the booking sample project.

The behavioural rules are specified in ``specifications/booking_validation.md``.
Every booking is a half-open calendar interval ``[start, end)``. The functions
do not read the current date, a timezone, or any external service.
"""

from __future__ import annotations

from datetime import date, datetime


def validate_booking(start_date: date, end_date: date) -> None:
    """Accept a booking whose start is strictly earlier than its end.

    Returns ``None`` when the interval is valid. Raises ``ValueError`` when
    the start is equal to or later than the end, and ``TypeError`` when either
    argument is not a ``datetime.date``. ``datetime`` values are rejected.
    """
    _require_interval(start_date, end_date, "start_date", "end_date")


def bookings_overlap(
    start_a: date,
    end_a: date,
    start_b: date,
    end_b: date,
) -> bool:
    """Return whether two valid half-open bookings share a date.

    The intervals overlap exactly when ``start_a < end_b`` and
    ``start_b < end_a``. An invalid interval raises the same errors as
    ``validate_booking``.
    """
    _require_interval(start_a, end_a, "start_a", "end_a")
    _require_interval(start_b, end_b, "start_b", "end_b")
    return start_a < end_b and start_b < end_a


def _require_date(value: object, name: str) -> date:
    if isinstance(value, datetime):
        raise TypeError(f"{name} must be a date, not a datetime")
    if not isinstance(value, date):
        raise TypeError(f"{name} must be a datetime.date")
    return value


def _require_interval(
    start: object,
    end: object,
    start_name: str,
    end_name: str,
) -> tuple[date, date]:
    start_date = _require_date(start, start_name)
    end_date = _require_date(end, end_name)
    if start_date >= end_date:
        raise ValueError(f"{start_name} must be earlier than {end_name}")
    return start_date, end_date


__all__ = ["bookings_overlap", "validate_booking"]
