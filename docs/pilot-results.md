# Small pilot: Gemini-generated test oracles

This note records one preliminary pilot evaluation of a personal technical project. The project is an AI reliability prototype and an experimental testing pipeline. The pilot is small, and it is not a statistically significant experiment. The numbers below come from four saved runs. Each condition was generated once.

## 1. Problem and questions

A language model can write both a program and the tests that are supposed to check it. A passing test only shows that the program and the assertion agree. If the assertion expects the wrong result, a faulty program can pass and a correct program can fail.

The oracle is the part of a test that decides the expected result. This lab asks three questions on two small Python tasks:

1. When a model writes tests from a public specification, how often do those tests disagree with an independent reference implementation?
2. When a test passes, does that pass hide a wrong oracle, and when a test fails, is the failure caused by the program or by an over-strict oracle?
3. Which recorded properties of the task, the specification, and the model output go together with those disagreements?

This pilot does not answer those questions in general. It checks whether the pipeline can generate a suite, run it in Docker, and compare it with a reference implementation and a small set of known faults.

## 2. Two sample projects

**E-commerce pricing** (`ecommerce-pricing`). `calculate_discount` and `calculate_order_total` price one order. A subtotal strictly above 100.00 receives a 10% discount. A subtotal of 100.00 or less receives no discount. The discount applies to the order subtotal, not to each item alone. Money is rounded half-up to 0.01.

**Booking validation** (`booking-validation`). `validate_booking` and `bookings_overlap` use half-open date intervals `[start, end)`. The start must be earlier than the end. Adjacent bookings do not overlap. Overlap and containment do overlap.

The public specifications and candidate reference implementations are in the repository. The private scenario catalogues and fault descriptions are not given to the model. A scan of the four saved `prompt.txt` files found none of these strings: `reference_oracles`, `faulty_output`, `ECOM-F1`, `ECOM-F2`, `ECOM-F3`, `BOOK-F1`, `BOOK-F2`, or `BOOK-F3`.

## 3. Model and prompt

| Item | Recorded value |
| --- | --- |
| Provider | `gemini` |
| Model | `gemini-3.5-flash-lite` |
| Prompt version | `v1` |
| Temperature | not set (provider default) |
| Seed | not set |
| Attempts per condition | 1 |

The same model, prompt version, and empty temperature and seed were stored on all four `run.json` files.

## 4. Conditions and procedure

Two generation conditions were used for each project:

- `specification_only`: the public specification, the public function names, and the generation instructions.
- `specification_and_implementation`: the same material plus the one allow-listed implementation file.

For each condition the pipeline asked Gemini for a JSON suite, checked that JSON against the local schema, ran the unchanged suite in Docker against the reference implementation, and then ran the same suite against each registered fault. A fault counts as detected only when at least one assertion-bearing test passes on the reference and fails by assertion on that fault. Infrastructure errors, timeouts, and import errors are excluded. None of those exclusions occurred in these four runs.

## 5. Results

| Project | Condition | Run ID | Tests | Reference passes | Eligible faults | Detected | Rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| E-commerce pricing | specification only | `20261202T124211Z-ecommerce-pricing-specification_only-3cbf466d` | 13 | 13 | 3 | 3 | 3/3 |
| E-commerce pricing | specification and implementation | `20261202T124647Z-ecommerce-pricing-specification_and_implementation-ad3d064b` | 6 | 6 | 3 | 3 | 3/3 |
| Booking validation | specification only | `20261202T124855Z-booking-validation-specification_only-49359a57` | 13 | 13 | 3 | 3 | 3/3 |
| Booking validation | specification and implementation | `20261202T125018Z-booking-validation-specification_and_implementation-432bc572` | 9 | 9 | 3 | 3 | 3/3 |

Across the four runs: **41** generated tests, **41** reference passes, **0** reference failures, **0** reference errors, and **0** excluded faults. Each run's rate is 3/3. Together that is **12/12** fault-condition comparisons. Those 12 comparisons cover **six** distinct registered faults, three in each project. They are not twelve different faults.

The suite sizes are 13, 6, 13, and 9. This note reports that difference. It does not explain it, and it does not claim that showing the implementation caused fewer tests.

## 6. Per-fault detection

Every outcome below is `detected`. No fault was excluded.

| Fault | Function replaced | Specification only | Specification and implementation |
| --- | --- | --- | --- |
| ECOM-F1 | `calculate_order_total` | detected (1 test) | detected (1 test) |
| ECOM-F2 | `calculate_discount` | detected (1 test) | detected (1 test) |
| ECOM-F3 | `calculate_order_total` | detected (1 test) | detected (1 test) |
| BOOK-F1 | `bookings_overlap` | detected (2 tests) | detected (1 test) |
| BOOK-F2 | `validate_booking` | detected (1 test) | detected (1 test) |
| BOOK-F3 | `bookings_overlap` | detected (2 tests) | detected (1 test) |

The parenthetical counts are the number of tests in that suite that met the detection rule. One detecting test is enough for the fault to count as detected.

## 7. Two generated assertions

These examples are copied from the specification-only `suite.json` files. They are model text. They are not a proof that the oracle is correct.

E-commerce pricing, test `test_calculate_discount_boundary_exact_threshold`. This test passed the reference and was the detecting test for ECOM-F2 in that run:

```text
from decimal import Decimal
from pricing import calculate_discount

def test_calculate_discount_boundary_exact_threshold():
    assert calculate_discount(Decimal("100.00")) == Decimal("0.00")
```

The stored description says a subtotal of 100.00 receives a 0.00 discount because it is not strictly greater than 100.

Booking validation, test `test_bookings_overlap_adjacent`. This test passed the reference and was one detecting test for BOOK-F1 in that run:

```text
from datetime import date
from validation import bookings_overlap

def test_bookings_overlap_adjacent():
    assert bookings_overlap(date(2024, 1, 1), date(2024, 1, 5), date(2024, 1, 5), date(2024, 1, 8)) is False
```

The stored description says adjacent bookings that share a boundary date do not overlap.

## 8. Interpretation

Schema validation succeeded for all four responses: each saved suite matched the local schema and was marked `validated`. That check is structural. It does not execute the tests.

Docker execution against the reference implementation then passed all 41 tests. On these cases, the generated expectations agreed with the candidate reference implementations. Agreement is not the same thing as a correct oracle. A wrong expectation can still match a wrong implementation, and these tasks use candidate references that were checked in repository tests, not a proof of industrial correctness.

Fault detection also succeeded for every registered fault in every condition of this single attempt. The suites contained at least one assertion that passed on the reference and failed on each corresponding faulty variant. That is evidence about these six faults only. The fault-detection rate is not an oracle-accuracy rate.

`accepted_as_validation` is true in each evaluation file because each suite had assertion-shaped statements and the reference run completed. The field does not mean the oracles are correct.

## 9. Limitations

- One generation attempt per condition. A second attempt could differ. No significance test is possible or claimed.
- Two small, deterministic tasks and six hand-written faults. The result does not generalise to industrial systems.
- One model, with temperature and seed left unset. The provider default may change.
- Showing the implementation changed the prompt. This pilot does not estimate the effect of that change. Different suite sizes are reported and not interpreted as a causal result.
- A reference pass can hide a wrong oracle if the reference and the assertion share the same mistake.
- Some tests check more than the specification requires. For example, `test_validate_booking_zero_length` in the booking specification-only suite expects the exception message to contain the words "earlier than". That test passed this reference. This pilot did not check whether a correct program with different wording would fail it.
- Static detection of `assert` or `pytest.raises` does not prove that an assertion encodes the right behaviour.
- Docker isolation reduces risk. It is not a proof that code cannot escape the container.
- The image tag is `oracle-lab-sandbox:local`. It is not pinned to a digest.

## 10. Four different judgements

| Judgement | What it means here | What it does not mean |
| --- | --- | --- |
| Schema validation | The model returned JSON that matched the suite schema, including source that parses | The tests are correct or safe to run on the host |
| Reference passing | Pytest in Docker reported that the test agreed with the staged reference implementation | The oracle is correct for every input |
| Fault detection | A test passed on the reference and failed by assertion on one registered fault | The suite finds faults in general, or that twelve comparisons are twelve faults |
| Oracle correctness | Not measured | A rate of 12/12 is not an accuracy score |

## 11. Reproducibility

Saved for each run, and not overwritten: `prompt.txt`, `raw_response.txt`, `suite.json`, `run.json`, `executions/<id>/execution.json`, and `evaluations/<id>/evaluation.json`. The API key is not stored in those files. The run directories are gitignored. Do not commit them.

The recorded sandbox was `oracle-lab-sandbox:local`, network disabled, 30 second limit, 256 MB memory, 1 CPU, and a process limit of 64.

From the repository root, using the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m oracle_lab --help
docker build -t oracle-lab-sandbox:local -f docker/Dockerfile .
.\.venv\Scripts\python.exe -m oracle_lab generate --task ecommerce --condition specification_only
.\.venv\Scripts\python.exe -m oracle_lab execute --run experiments/runs/<run-id>
.\.venv\Scripts\python.exe -m oracle_lab evaluate --run experiments/runs/<run-id>
```

Replace `<run-id>` with one of the four IDs above to repeat execution or evaluation on a saved suite. A new `generate` call creates a new directory. It does not replace these four runs. Set `ORACLE_LAB_LLM_PROVIDER`, `ORACLE_LAB_LLM_MODEL`, and `ORACLE_LAB_LLM_API_KEY` in the gitignored `.env` file. This pilot used provider `gemini` and model `gemini-3.5-flash-lite`.

## 12. Future improvements

- Repeat each condition several times with a fixed temperature and seed, and report the spread.
- Add faults that the current suites do not target, and report misses separately from detections.
- Score each assertion against the private scenario catalogue, so a reference pass can be separated from an independent expected output.
- Compare more than one model without changing the prompt version or the task allow-list.
- Keep the claim limited to the runs that were actually saved.
