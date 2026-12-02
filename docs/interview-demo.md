# Ten-minute interview demonstration

Use this order. The spoken lines are short on purpose. Open the files before you start. Do not generate a new suite during the demo unless you want a live call. The saved runs already contain the pilot results.

Interpreter, from the repository root:

```powershell
.\.venv\Scripts\python.exe -m oracle_lab --help
```

Do not use `C:\Python312\python.exe`. That interpreter does not have the package installed.

## 0:00 — Why this project (about 1 minute)

Open `README.md`.

Say:

"A language model can write a program and also write the tests for that program. If a test passes, the program and the test agree. They can still both be wrong. I study the oracle, which is the part of the test that says what the result should be. This repository is a small lab for that question. It is a personal prototype, not an official university system."

## 1:00 — Pipeline (about 90 seconds)

Open these files in this order:

1. `src/oracle_lab/tasks.py` — the two public tasks and the file allow-list.
2. `src/oracle_lab/generation/prompt.py` — prompt version `v1`.
3. `src/oracle_lab/llm/gemini_adapter.py` — one Gemini call, structured JSON, no second model.
4. `src/oracle_lab/generation/validate.py` — schema check. The source is parsed, not executed.
5. `src/oracle_lab/execution/runner.py` — Docker only.
6. `src/oracle_lab/evaluation/metrics.py` — when a known fault counts as detected.

Say:

"The pipeline has four steps. First it builds a prompt from an allow-list. The private answer catalogue is not in that list. Second, Gemini returns JSON tests. Third, Docker runs those tests. Fourth, we compare the reference program with a few known faulty versions. The host computer does not import the generated tests."

## 2:30 — Generation and validation (about 90 seconds)

Open:

`experiments/runs/20261202T124211Z-ecommerce-pricing-specification_only-3cbf466d/run.json`

Then open `suite.json` in the same folder.

Say:

"This run asked Gemini, model gemini-3.5-flash-lite, with prompt v1. The condition was the specification only. Validation status is validated. That means the JSON matched our schema. It does not mean the tests are correct. The suite has 13 tests. I can show one assertion: a subtotal of 100.00 expects a discount of 0.00."

Point at `test_calculate_discount_boundary_exact_threshold` in `suite.json`.

Command, only if you need to show the CLI shape. It does not call the model:

```powershell
.\.venv\Scripts\python.exe -m oracle_lab generate --help
```

## 4:00 — Docker isolation (about 90 seconds)

Open `docker/README.md` and `docker/Dockerfile`.

Say:

"The tests run in a container. The network is off. The process is not root. The file system is read-only, except a small temporary report directory. We do not mount the whole repository, the private answers, or the Docker socket. A failed test is a real test failure. If Docker itself fails, we record that separately and we do not call it a detected fault."

The saved execution for the reference is:

`experiments/runs/20261202T124211Z-ecommerce-pricing-specification_only-3cbf466d/executions/20261202T124530Z-1c3f6662/execution.json`

Say:

"This file says the reference run passed, and isolation was enforced. All 13 tests passed on the reference."

## 5:30 — Fault evaluation (about 2 minutes)

Open:

`experiments/runs/20261202T124211Z-ecommerce-pricing-specification_only-3cbf466d/evaluations/20261202T124530Z-1c3f6662/evaluation.json`

Say:

"The same tests then run against three known faults. A fault is detected only when a test passes on the reference and fails by assertion on the faulty version. An error or a timeout does not count. In this file the rate is 3 out of 3. The field accepted_as_validation only means the suite had assertions and the reference run finished. It does not mean the oracles are correct."

Optional command, which repeats evaluation and writes a new report directory. It does not call Gemini:

```powershell
.\.venv\Scripts\python.exe -m oracle_lab evaluate --run experiments/runs/20261202T124211Z-ecommerce-pricing-specification_only-3cbf466d
```

Skip this command if you are short of time. The saved report is enough.

## 7:30 — Pilot findings (about 90 seconds)

Open `docs/pilot-results.md`.

Say:

"I ran four conditions, once each. Two projects, and two prompts: specification only, or specification plus the implementation. The model was gemini-3.5-flash-lite. Together the model wrote 41 tests. All 41 passed the reference implementations. Each suite detected all three faults for its project. That is 12 detections out of 12 comparisons. There are only six different faults, not twelve. The booking example is an adjacent stay. The test expects overlap to be false. That test caught the fault where adjacent dates are treated as overlap."

The four run IDs:

- `20261202T124211Z-ecommerce-pricing-specification_only-3cbf466d`
- `20261202T124647Z-ecommerce-pricing-specification_and_implementation-ad3d064b`
- `20261202T124855Z-booking-validation-specification_only-49359a57`
- `20261202T125018Z-booking-validation-specification_and_implementation-432bc572`

## 9:00 — Limitations (about 1 minute)

Say:

"This is a small pilot. I used one attempt per condition, one model, and two toy programs. I do not claim statistical significance. I do not claim that the oracles are one hundred percent correct. Passing the reference is not proof. Detecting these faults is evidence only about these faults. The suite sizes were different, and I do not claim that showing the code caused fewer tests. The next step is to repeat the runs and to score each assertion against the private scenarios, which the model never sees."

## If something fails during the demo

- `No module named oracle_lab`: use `.\.venv\Scripts\python.exe`, not system Python.
- Do not read `.env` on screen. It contains the API key.
- Do not open `reference_oracles/`. Those files are the private answers.
- A new generate command spends an API call and creates a fifth run. The four IDs above stay unchanged.
