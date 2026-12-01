"""Intentional e-commerce faults.

Each function is a separate callable. Nothing here replaces or patches
``sample_projects.ecommerce.pricing``. Validation helpers are reused so the
only difference from the reference is the rule named in ``faults.json``.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from sample_projects.ecommerce.pricing import (
    _THRESHOLD,
    _money_input,
    _price_sequence,
    _quantize,
    calculate_discount,
)


def discount_rate_20(prices: Sequence[Decimal]) -> Decimal:
    """ECOM-F1: discount the order subtotal by 20% instead of 10%."""
    checked = _price_sequence(prices)
    subtotal = sum(checked, Decimal("0.00"))
    if subtotal > _THRESHOLD:
        discount = _quantize(subtotal * Decimal("0.20"))
    else:
        discount = Decimal("0.00")
    return _quantize(subtotal - discount)


def discount_inclusive_threshold(subtotal: Decimal) -> Decimal:
    """ECOM-F2: apply the 10% discount when the subtotal is greater than or equal to 100.00."""
    checked = _money_input(subtotal, name="subtotal")
    if checked >= _THRESHOLD:
        return _quantize(checked * Decimal("0.10"))
    return Decimal("0.00")


def order_total_per_item(prices: Sequence[Decimal]) -> Decimal:
    """ECOM-F3: discount each item on its own, then add the item totals."""
    checked = _price_sequence(prices)
    total = Decimal("0.00")
    for price in checked:
        total += price - calculate_discount(price)
    return _quantize(total)


FAULTS = {
    "ECOM-F1": discount_rate_20,
    "ECOM-F2": discount_inclusive_threshold,
    "ECOM-F3": order_total_per_item,
}
