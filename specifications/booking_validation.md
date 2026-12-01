# Booking validation

## Purpose

Decide whether a booking interval is valid, and whether two bookings overlap. The module does not store bookings, query a database, or compare dates with today.

## Function signatures

```python
def validate_booking(start_date: date, end_date: date) -> None: ...


def bookings_overlap(
    start_a: date,
    end_a: date,
    start_b: date,
    end_b: date,
) -> bool: ...
```

`date` means `datetime.date`.

## Input types

Each argument must be an instance of `datetime.date` and must not be an instance of `datetime.datetime`. A `datetime` is a subclass of `date`, so the functions reject it explicitly rather than treating it as a calendar date. Strings, `None`, and other types are rejected. Values are not parsed from text by these functions.

## Expected outputs

`validate_booking` returns `None` when the interval is valid. `bookings_overlap` returns `True` or `False` only after both intervals have been accepted as valid.

## Interval convention

A booking occupies the half-open interval `[start, end)`. The start date is included. The end date is not. A stay that begins on 1 January and ends on 5 January occupies 1, 2, 3, and 4 January. It does not occupy 5 January, so another booking may start on 5 January.

## Business rules

### BOOK-R1. The start must be earlier than the end

`validate_booking` accepts an interval only when `start_date < end_date`. If the start is later than the end, it raises `ValueError`. The message contains `earlier than`.

### BOOK-R2. A zero-length booking is invalid

If `start_date == end_date`, the interval is empty and invalid. The function raises `ValueError` with the same `earlier than` message. The shortest valid booking is one calendar day, for example 1 July through 2 July, which occupies only 1 July.

### BOOK-R3. Intervals are half-open

Overlap uses the half-open convention above. A booking that ends on 1 February, `[2024-01-31, 2024-02-01)`, does not include 1 February.

### BOOK-R4. Adjacent bookings do not overlap

`[start_a, end_a)` and `[start_b, end_b)` do not overlap when one starts on the day the other ends. `[2024-01-01, 2024-01-05)` and `[2024-01-05, 2024-01-08)` do not overlap. `bookings_overlap` returns `False`.

### BOOK-R5. Partial overlap and identical intervals

Two valid bookings overlap if and only if `start_a < end_b` and `start_b < end_a`. A partial overlap such as `[2024-03-01, 2024-03-10)` with `[2024-03-09, 2024-03-12)` returns `True`. The same formula makes two identical intervals overlap, so that pair also returns `True`. A gap, such as `[2024-01-01, 2024-01-02)` with `[2024-01-03, 2024-01-04)`, returns `False`.

### BOOK-R6. Containment is an overlap

If every date of one booking is inside the other, the bookings overlap. `[2024-06-01, 2024-06-10)` contains `[2024-06-03, 2024-06-04)`, so `bookings_overlap` returns `True`.

### BOOK-R7. Invalid intervals are rejected by the overlap check

`bookings_overlap` validates both intervals before comparing them. An equal or reversed pair raises `ValueError` and does not return a boolean. The message contains `earlier than`.

### BOOK-R8. Only calendar dates are accepted

A `datetime` argument raises `TypeError`. The message contains `not a datetime`. Any other non-date, including a string, raises `TypeError`. The message contains `datetime.date`.

## Boundary cases

| Case | Call | Result |
| --- | --- | --- |
| Shortest valid stay | `validate_booking(date(2024, 7, 1), date(2024, 7, 2))` | `None` |
| Same day | `validate_booking(date(2024, 4, 1), date(2024, 4, 1))` | `ValueError` |
| Reversed | `validate_booking(date(2024, 4, 5), date(2024, 4, 1))` | `ValueError` |
| Adjacent | 1–5 January with 5–8 January | `False` |
| Adjacent across a month | 31 January–1 February with 1–5 February | `False` |
| Partial overlap | 1–10 March with 9–12 March | `True` |
| Contained | 1–10 June with 3–4 June | `True` |
| Identical | 1–10 June with 1–10 June | `True` |
| Gap | 1–2 January with 3–4 January | `False` |

Dates in this table are `datetime.date` values. The year 2024 is an ordinary example year, not a dependency on the current date.

## Invalid input behaviour

Both functions raise before returning a boolean or `None` when an argument has the wrong type or an interval is empty or reversed. They do not repair the interval.

## Examples

```python
validate_booking(date(2024, 1, 1), date(2024, 1, 5)) is None

bookings_overlap(
    date(2024, 1, 1),
    date(2024, 1, 5),
    date(2024, 1, 5),
    date(2024, 1, 8),
) is False

bookings_overlap(
    date(2024, 6, 1),
    date(2024, 6, 10),
    date(2024, 6, 3),
    date(2024, 6, 4),
) is True
```

## Assumptions

- There is no opening-hours rule, minimum stay beyond the one-day interval, or maximum stay.
- The functions do not call `date.today` and do not attach a timezone.
- Overlap is symmetric: swapping the two bookings does not change a valid result.
- No booking is stored. Each call is independent.
