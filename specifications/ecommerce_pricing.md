# E-commerce pricing

## Purpose

Price a single order in pounds sterling. The module has no tax, shipping, customer history, or external pricing service. Currency symbols are documentation only; the functions exchange `Decimal` values.

## Function signatures

```python
def calculate_discount(subtotal: Decimal) -> Decimal: ...


def calculate_order_total(prices: Sequence[Decimal]) -> Decimal: ...
```

`calculate_discount` takes the order subtotal, not an individual item price. `prices` is the list or tuple of item prices in that order.

## Input types

- A money input is a finite `decimal.Decimal`.
- It must be exactly representable with at most two decimal places. `Decimal("100")`, `Decimal("100.0")`, and `Decimal("100.00")` are the same value and are accepted. `Decimal("100.001")` is rejected.
- `int`, `float`, `str`, and `bool` are not coerced.
- `prices` must be a `Sequence` of money inputs, such as a list or tuple. `str`, `bytes`, a generator, a set, and `None` are rejected because they are not sequences of prices.

## Expected outputs

Both functions return a `Decimal` quantized to two decimal places. They do not return `float` or a formatted string.

`calculate_discount` returns the discount amount. `calculate_order_total` returns the amount payable, which is the subtotal minus that discount.

## Business rules

### ECOM-R1. Ten percent only above £100

If the order subtotal is strictly greater than `100.00`, the discount is 10% of that subtotal.

### ECOM-R2. No discount at £100 or below

If the order subtotal is less than or equal to `100.00`, the discount is `0.00`. Equality is not enough to qualify.

### ECOM-R3. Discount the order once

The discount is calculated from the sum of the item prices. It is not calculated separately for each item and then added up. Two items of `60.00` have a subtotal of `120.00` and therefore receive one order-level discount.

### ECOM-R4. Negative money is invalid

A negative subtotal, or any negative item price, raises `ValueError`. The message contains `negative`. No discount is returned for that call.

### ECOM-R5. An empty order totals zero

`calculate_order_total([])` returns `0.00`. There is no subtotal to discount.

### ECOM-R6. Round half-up to a penny

The discount amount is `subtotal * Decimal("0.10")`, quantized to `Decimal("0.01")` with `ROUND_HALF_UP` (ties away from zero). The payable total is the subtotal minus that quantized discount, quantized the same way. Inputs are not rounded into compliance; an input that already needs more than two decimal places is invalid under ECOM-R7.

For a subtotal of `100.01`, `100.01 * 0.10` is `10.001`. The third decimal digit is `1`, so half-up quantization leaves `10.00`. The payable total is `90.01`.

For a subtotal of `100.05`, `100.05 * 0.10` is `10.005`. The third decimal digit is `5`, so half-up quantization produces `10.01`. The payable total is `90.04`.

### ECOM-R7. Reject values that are not two-place decimals

- A non-`Decimal` money input raises `TypeError`. The message contains `Decimal`.
- A non-finite `Decimal`, including NaN and infinity, raises `ValueError`. The message contains `finite`.
- A finite `Decimal` that is not equal to itself quantized to two decimal places raises `ValueError`. The message contains `decimal places`.

### ECOM-R8. Reject a non-sequence of prices

If `prices` is not a sequence, or is a `str` or `bytes`, `calculate_order_total` raises `TypeError`. The message contains `sequence`.

## Boundary cases

| Subtotal | Discount | Payable total |
| --- | ---: | ---: |
| 0.00 | 0.00 | 0.00 |
| 80.00 | 0.00 | 80.00 |
| 100.00 | 0.00 | 100.00 |
| 100.01 | 10.00 | 90.01 |
| 200.00 | 20.00 | 180.00 |

An order of `50.00` and `50.01` has subtotal `100.01`, discount `10.00`, and payable total `90.01`. An order of `60.00` and `60.00` has subtotal `120.00`, discount `12.00`, and payable total `108.00`.

## Invalid input behaviour

| Call | Result |
| --- | --- |
| `calculate_discount(Decimal("-0.01"))` | `ValueError` |
| `calculate_discount(Decimal("100.001"))` | `ValueError` |
| `calculate_discount(Decimal("NaN"))` | `ValueError` |
| `calculate_discount(100)` | `TypeError` |
| `calculate_order_total(["10.00"])` | `TypeError` |
| `calculate_order_total(None)` | `TypeError` |
| `calculate_order_total([Decimal("10.00"), Decimal("-1.00")])` | `ValueError` |

## Examples

```python
calculate_discount(Decimal("100.00")) == Decimal("0.00")
calculate_discount(Decimal("100.01")) == Decimal("10.00")
calculate_order_total(()) == Decimal("0.00")
calculate_order_total([Decimal("60.00"), Decimal("60.00")]) == Decimal("108.00")
```

Item order does not matter: `[Decimal("80.00"), Decimal("30.00")]` and the reversed list both total `99.00`.

## Assumptions

- Amounts are pounds, but the functions do not format `£` and do not convert currency.
- A zero item price is valid and adds nothing to the subtotal.
- There is one order per call. There is no persistence.
- The implementation is deterministic and does not read the clock, the network, or the process environment.
