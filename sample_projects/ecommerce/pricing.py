"""Order pricing for the e-commerce sample project.

The behavioural rules are specified in ``specifications/ecommerce_pricing.md``.
Money values are ``Decimal`` amounts with at most two decimal places. A
discount is rounded half-up to the nearest penny.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

_CENT = Decimal("0.01")
_THRESHOLD = Decimal("100.00")
_RATE = Decimal("0.10")


def calculate_discount(subtotal: Decimal) -> Decimal:
    """Return the order discount for ``subtotal``.

    The discount is 10% when ``subtotal`` is strictly greater than 100.00,
    and 0.00 otherwise. The result is quantized half-up to two decimal places.
    """
    checked = _money_input(subtotal, name="subtotal")
    if checked > _THRESHOLD:
        return _quantize(checked * _RATE)
    return Decimal("0.00")


def calculate_order_total(prices: Sequence[Decimal]) -> Decimal:
    """Return the payable total for one order.

    The total is the sum of the item prices minus ``calculate_discount`` of
    that sum. An empty sequence totals 0.00. ``str`` and ``bytes`` are not
    treated as sequences of prices.
    """
    checked = _price_sequence(prices)
    subtotal = sum(checked, Decimal("0.00"))
    return _quantize(subtotal - calculate_discount(subtotal))


def _money_input(value: object, *, name: str) -> Decimal:
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} must be a Decimal")
    if not value.is_finite():
        raise ValueError(f"{name} must be finite")
    if value != value.quantize(_CENT):
        raise ValueError(f"{name} must have at most two decimal places")
    if value < 0:
        raise ValueError(f"{name} must not be negative")
    return value.quantize(_CENT)


def _price_sequence(prices: object) -> tuple[Decimal, ...]:
    if isinstance(prices, (str, bytes)) or not isinstance(prices, Sequence):
        raise TypeError("prices must be a sequence of Decimal values")
    return tuple(_money_input(item, name="price") for item in prices)


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


__all__ = ["calculate_discount", "calculate_order_total"]
