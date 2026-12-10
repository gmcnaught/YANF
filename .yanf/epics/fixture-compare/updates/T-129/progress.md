# T-129 progress

## 2026-12-09
- Did: added the `define-ledger` eval case under `evals/define/ledger/`
  (`case.yaml`, `prompt.md`, `scaffold.sh`, `repo/` with three files, eleven
  graders) and widened `tests/test_eval_cases.py` to every case under
  `evals/define/`. Commit `8b28661`. No model run (the task needs none).
- Verified: `yanf check --task T-129` PASS in 86s (test step 85s).
  `tests/test_eval_cases.py`: 52 tests, 3.0s. `tests/test_e2e_fixture.py`
  passes unchanged. The tests were seen failing first (42 of 51, no ledger
  case), then passing.
- Tests, by acceptance criterion:
  1. Scaffold: `ScaffoldChecks` runs once per case (`ScaffoldTextkitTest`,
     `ScaffoldLedgerTest`, made in a loop over `DEFINE_CASES`): `CLAUDE.md`
     renamed, `yanf validate` clean, PRD `draft` at its path, I-001 `promoted`
     with the case's kind (`bug` for ledger) and title, one commit, clean tree,
     no remote, the sample project's tests pass.
  2. Rounding error: `LedgerTest.test_the_sample_amounts_dont_sum_to_their_exact_total`
     (`ledger.SAMPLE` is `0.10`, `0.20`, `0.30`; `total` gives
     `0.6000000000000001`, the exact decimal total is `0.60`, and
     `balanced(…, '0.60')` is `False`).
  3. Line count: `test_the_sample_project_is_under_100_lines` counts all three
     files under `repo/` (44 lines).
  4. Grader sets: `GraderSetTest`. `grader_set_differences` compares the grader
     files' text after replacing the PRD path and the package directory. Negative
     rows: a grader added to one case only (each case in turn), one removed, and
     five changed files (bound, pattern, PRD path, package directory, one
     directory fewer).
  5. Containment and engine: `test_every_case_stays_inside_the_repository`
     (unchanged, finds ledger by glob) plus a row that each define case is among
     those checked and its two entries resolve to `plugins/yanf-sdlc` and
     `plugins/yanf` of this repository; `ScaffoldEngineTest` runs both of its
     rows for each case.
  - `test_the_tests_know_every_define_case` fails when a case directory is added
    without a `DEFINE_CASES` row.
- Decided: **`total` adds in a loop, not with `sum()`.** Observed on Python
  3.15: `sum([0.1, 0.2, 0.3])` returns `0.6` (the built-in compensates for float
  error from 3.12), so with `sum()` the bug would exist only on 3.11. A test
  keeps `sum(` out of the package.
- Decided: **the code graders name `ledger/`, not `textkit/`**
  (`code-untouched-write`, `-edit`: pattern and comment). The task says the
  graders are the same "with the PRD path changed"; left unchanged, those two
  would guard a directory a ledger workspace doesn't have. The grader-set test
  therefore sets aside two values per case, the PRD path and the package
  directory, and nothing else.
- Decided: PRD name `exact-totals`; intake title "Balance check fails on
  amounts that add up". The intake text gives the symptom, the three amounts,
  the expected and the actual total, and no cause (a test checks it names no
  `float`, `decimal`, `binary` or `rounding`). The cause and the fix's behavior
  (`Decimal`, errors, what is out) are in `prompt.md`'s six answers.
- Decided: ledger's `scaffold.sh` has no `--lib` mode: only
  `tests/e2e/make_fixture.sh` uses textkit's, and nothing sources ledger's.
  It `touch`es `tests/__init__.py`, as textkit's does (the scope lists three
  `repo/` files).
- Decided: the regex graders of both cases are run on the existing sample PRDs
  (textkit's): the patterns are the same in both cases, which the grader-set
  test holds. No new file under `tests/data/eval/`.
- Note: the constants `SCAFFOLD` and `GRADERS` and `run_scaffold`'s default
  script were removed from the test file; `CASE` stays (the probe test and
  `make_case` use it).
- Open (outside the scope, not changed): `evals/README.md` names only
  `define/textkit/` and `--case define-textkit` in its examples; it already
  gives `--case 'define-*'`.
- Open: no model has run `define-ledger`. Unknown until T-134's run: whether the
  prompt's answers are enough for a PRD with `Open Questions: None`.
