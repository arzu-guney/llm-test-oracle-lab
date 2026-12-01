"""Callables for the reference behaviour and the isolated faults.

The reference callables are the sample-project implementations. The fault
callables live next to this registry and are selected by fault id. Importing
one fault does not change the reference functions.
"""

from __future__ import annotations

from collections.abc import Callable

from reference_oracles.booking.faults import FAULTS as BOOKING_FAULTS
from reference_oracles.ecommerce.faults import FAULTS as ECOMMERCE_FAULTS
from sample_projects.booking.validation import bookings_overlap, validate_booking
from sample_projects.ecommerce.pricing import calculate_discount, calculate_order_total

ReferenceCallable = Callable[..., object]

REFERENCE: dict[tuple[str, str], ReferenceCallable] = {
    ("ecommerce", "calculate_discount"): calculate_discount,
    ("ecommerce", "calculate_order_total"): calculate_order_total,
    ("booking", "validate_booking"): validate_booking,
    ("booking", "bookings_overlap"): bookings_overlap,
}

FAULTS: dict[str, ReferenceCallable] = {**ECOMMERCE_FAULTS, **BOOKING_FAULTS}
