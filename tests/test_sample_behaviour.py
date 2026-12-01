"""Direct checks of the sample implementations and each intentional fault."""

from datetime import date, datetime
from decimal import Decimal

import pytest

from reference_oracles.booking.faults import (
    overlap_counts_adjacent,
    overlap_misses_containment,
    validate_allows_equal_dates,
)
from reference_oracles.ecommerce.faults import (
    discount_inclusive_threshold,
    discount_rate_20,
    order_total_per_item,
)
from sample_projects.booking.validation import bookings_overlap, validate_booking
from sample_projects.ecommerce.pricing import calculate_discount, calculate_order_total


def test_pricing_boundaries_from_the_specification() -> None:
    assert calculate_discount(Decimal("0.00")) == Decimal("0.00")
    assert calculate_discount(Decimal("80.00")) == Decimal("0.00")
    assert calculate_discount(Decimal("100.00")) == Decimal("0.00")
    assert calculate_discount(Decimal("100.01")) == Decimal("10.00")
    assert calculate_discount(Decimal("200.00")) == Decimal("20.00")
    assert calculate_discount(Decimal("100.05")) == Decimal("10.01")
    assert calculate_order_total(()) == Decimal("0.00")
    assert calculate_order_total([Decimal("0.00")]) == Decimal("0.00")
    assert calculate_order_total([Decimal("80.00")]) == Decimal("80.00")
    assert calculate_order_total([Decimal("100.00")]) == Decimal("100.00")
    assert calculate_order_total([Decimal("50.00"), Decimal("50.01")]) == Decimal("90.01")
    assert calculate_order_total([Decimal("200.00")]) == Decimal("180.00")
    assert calculate_order_total([Decimal("100.05")]) == Decimal("90.04")
    assert calculate_order_total([Decimal("60.00"), Decimal("60.00")]) == Decimal("108.00")
    assert calculate_order_total([Decimal("80.00"), Decimal("30.00")]) == Decimal("99.00")
    assert calculate_order_total([Decimal("30.00"), Decimal("80.00")]) == Decimal("99.00")


def test_pricing_rejects_invalid_money() -> None:
    with pytest.raises(ValueError, match="negative"):
        calculate_discount(Decimal("-0.01"))
    with pytest.raises(ValueError, match="decimal places"):
        calculate_order_total([Decimal("10.00"), Decimal("1.001")])
    with pytest.raises(ValueError, match="finite"):
        calculate_discount(Decimal("Infinity"))
    with pytest.raises(TypeError, match="Decimal"):
        calculate_discount(100)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="sequence"):
        calculate_order_total("10.00")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="sequence"):
        calculate_order_total(price for price in [Decimal("10.00")])
    with pytest.raises(TypeError, match="sequence"):
        calculate_order_total({Decimal("10.00")})  # type: ignore[arg-type]


def test_ecommerce_faults_are_distinguishable_and_do_not_patch_the_reference() -> None:
    assert discount_rate_20([Decimal("200.00")]) == Decimal("160.00")
    assert calculate_order_total([Decimal("200.00")]) == Decimal("180.00")
    assert discount_rate_20([Decimal("100.00")]) == Decimal("100.00")

    assert discount_inclusive_threshold(Decimal("100.00")) == Decimal("10.00")
    assert calculate_discount(Decimal("100.00")) == Decimal("0.00")
    assert discount_inclusive_threshold(Decimal("80.00")) == Decimal("0.00")
    assert discount_inclusive_threshold(Decimal("200.00")) == Decimal("20.00")

    assert order_total_per_item([Decimal("60.00"), Decimal("60.00")]) == Decimal("120.00")
    assert calculate_order_total([Decimal("60.00"), Decimal("60.00")]) == Decimal("108.00")
    assert order_total_per_item([Decimal("200.00")]) == Decimal("180.00")


def test_booking_boundaries_from_the_specification() -> None:
    assert validate_booking(date(2024, 1, 1), date(2024, 1, 5)) is None
    assert validate_booking(date(2024, 7, 1), date(2024, 7, 2)) is None
    adjacent = bookings_overlap(
        date(2024, 1, 1), date(2024, 1, 5), date(2024, 1, 5), date(2024, 1, 8)
    )
    month_boundary = bookings_overlap(
        date(2024, 1, 31), date(2024, 2, 1), date(2024, 2, 1), date(2024, 2, 5)
    )
    assert adjacent is False
    assert month_boundary is False
    assert bookings_overlap(
        date(2024, 3, 1), date(2024, 3, 10), date(2024, 3, 9), date(2024, 3, 12)
    )
    assert bookings_overlap(date(2024, 6, 1), date(2024, 6, 10), date(2024, 6, 3), date(2024, 6, 4))
    assert bookings_overlap(
        date(2024, 6, 1), date(2024, 6, 10), date(2024, 6, 1), date(2024, 6, 10)
    )
    assert (
        bookings_overlap(date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4))
        is False
    )


def test_booking_rejects_invalid_intervals_and_types() -> None:
    with pytest.raises(ValueError, match="earlier than"):
        validate_booking(date(2024, 4, 1), date(2024, 4, 1))
    with pytest.raises(ValueError, match="earlier than"):
        bookings_overlap(date(2024, 5, 4), date(2024, 5, 1), date(2024, 5, 1), date(2024, 5, 2))
    with pytest.raises(TypeError, match="not a datetime"):
        validate_booking(datetime(2024, 1, 1), date(2024, 1, 2))
    with pytest.raises(TypeError, match="datetime.date"):
        validate_booking("2024-01-01", date(2024, 1, 2))  # type: ignore[arg-type]


def test_booking_faults_are_distinguishable_and_do_not_patch_the_reference() -> None:
    assert overlap_counts_adjacent(
        date(2024, 1, 1), date(2024, 1, 5), date(2024, 1, 5), date(2024, 1, 8)
    )
    assert (
        bookings_overlap(date(2024, 1, 1), date(2024, 1, 5), date(2024, 1, 5), date(2024, 1, 8))
        is False
    )
    assert overlap_counts_adjacent(
        date(2024, 6, 1), date(2024, 6, 10), date(2024, 6, 3), date(2024, 6, 4)
    )

    assert validate_allows_equal_dates(date(2024, 4, 1), date(2024, 4, 1)) is None
    with pytest.raises(ValueError, match="earlier than"):
        validate_booking(date(2024, 4, 1), date(2024, 4, 1))
    with pytest.raises(ValueError, match="earlier than"):
        validate_allows_equal_dates(date(2024, 4, 5), date(2024, 4, 1))

    assert (
        overlap_misses_containment(
            date(2024, 6, 1), date(2024, 6, 10), date(2024, 6, 3), date(2024, 6, 4)
        )
        is False
    )
    assert bookings_overlap(date(2024, 6, 1), date(2024, 6, 10), date(2024, 6, 3), date(2024, 6, 4))
    assert overlap_misses_containment(
        date(2024, 3, 1), date(2024, 3, 10), date(2024, 3, 9), date(2024, 3, 12)
    )
    assert (
        overlap_misses_containment(
            date(2024, 1, 1), date(2024, 1, 5), date(2024, 1, 5), date(2024, 1, 8)
        )
        is False
    )
