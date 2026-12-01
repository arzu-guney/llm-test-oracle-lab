# Reference oracles

This directory is private experimental material. A future LLM test generator must not read it. The allow-list is `oracle_lab.tasks.generation_paths`. Its default condition returns a specification file and nothing from this directory.

The sample-project modules are candidate reference implementations. The tests check them against the written specifications and against the scenarios here. Agreement on this finite suite is not a proof that the implementations are correct, and it is not an LLM experiment.

## What is stored here

| Path | Contents |
| --- | --- |
| `ecommerce/scenarios.json` | Inputs and reference outputs for pricing |
| `ecommerce/faults.json` | Intentional pricing faults and the cases that distinguish them |
| `booking/scenarios.json` | Inputs and reference outputs for bookings |
| `booking/faults.json` | Intentional booking faults and the cases that distinguish them |
| `ecommerce/faults.py`, `booking/faults.py` | Faulty callables. Each fault is a separate function |
| `codec.py` | Decoder and catalogue cross-checks |
| `registry.py` | Maps function names and fault ids to those callables |

Calling a faulty function does not patch the sample-project module. The reference functions stay unchanged.

## JSON encoding

Schema version is `"1"`. Models in `oracle_lab.fixtures` reject unknown fields.

Money shorthand, used for ordinary prices, subtotals, and money outputs:

- JSON string matching `-?[0-9]+\.[0-9]{2}`
- Decoded with `decimal.Decimal(value)`
- Examples: `"0.00"`, `"100.01"`, `"-0.01"`

Date shorthand, used for ordinary booking dates:

- JSON string `YYYY-MM-DD`
- Decoded with `datetime.date.fromisoformat`
- Example: `"2024-01-05"`

Special inputs are objects because the shorthand cannot represent a rejected type or a three-place decimal:

| `type` | `value` | Python value |
| --- | --- | --- |
| `int` | string, such as `"100"` | `int` |
| `str` | string | that string, not a `Decimal` or `date` |
| `float` | string | `float` |
| `bool` | JSON `true` or `false` | `bool` |
| `none` | omitted | `None` |
| `decimal` | string passed to `Decimal` | exact `Decimal`, including `"100.001"` |
| `decimal_nan` | omitted | `Decimal("NaN")` |
| `decimal_infinity` | omitted | `Decimal("Infinity")` |
| `datetime` | naive ISO string | `datetime.fromisoformat`, without a timezone |

Expected results:

- `"kind": "value"` with a two-place decimal string for both pricing functions
- `"kind": "value"` with `null` when `validate_booking` accepts an interval
- `"kind": "value"` with `true` or `false` for `bookings_overlap`
- `"kind": "exception"` with `exception_type` of `ValueError` or `TypeError`, and a `match` substring of the message

A list such as `"prices": ["60.00", "60.00"]` decodes to a list of `Decimal` values. Argument names match the function parameters.

## Fault checks

Each fault names one primary `distinguishing_scenario_id`. Every check either records the faulty output or says the faulty callable still agrees with the reference. The faulty output is required to differ from the reference output. These checks define the fault. They are not a measured detection rate for generated tests.
