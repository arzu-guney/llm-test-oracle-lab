"""Intentional booking faults.

Each function is a separate callable. Nothing here replaces or patches
``sample_projects.booking.validation``. Date checks are reused so a fault
does not also drop the datetime rejection unless that is the stated fault.
"""

from __future__ import annotations

from datetime import date

from sample_projects.booking.validation import _require_date, _require_interval


def overlap_counts_adjacent(
    start_a: date,
    end_a: date,
    start_b: date,
    end_b: date,
) -> bool:
    """BOOK-F1: treat bookings that only touch at an endpoint as overlapping."""
    _require_interval(start_a, end_a, "start_a", "end_a")
    _require_interval(start_b, end_b, "start_b", "end_b")
    return start_a <= end_b and start_b <= end_a


def validate_allows_equal_dates(start_date: date, end_date: date) -> None:
    """BOOK-F2: accept a booking whose start date equals its end date."""
    start = _require_date(start_date, "start_date")
    end = _require_date(end_date, "end_date")
    if start > end:
        raise ValueError("start_date must be earlier than end_date")


def overlap_misses_containment(
    start_a: date,
    end_a: date,
    start_b: date,
    end_b: date,
) -> bool:
    """BOOK-F3: report only a proper partial overlap.

    Strict containment returns false. Identical intervals also return false,
    because neither interval extends past the other. Adjacent bookings stay
    non-overlapping.
    """
    _require_interval(start_a, end_a, "start_a", "end_a")
    _require_interval(start_b, end_b, "start_b", "end_b")
    first_extends_past_second = start_a < start_b < end_a and end_b > end_a
    second_extends_past_first = start_b < start_a < end_b and end_a > end_b
    return first_extends_past_second or second_extends_past_first


FAULTS = {
    "BOOK-F1": overlap_counts_adjacent,
    "BOOK-F2": validate_allows_equal_dates,
    "BOOK-F3": overlap_misses_containment,
}
