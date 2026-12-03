---
task: T-031
result: FAIL
created: 2026-12-03T21:45:30Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-031/check.json
checks_passed: true
unchecked: false
commit: d0655efa6436640b7f6621133a6b39f99e7fb1ee2c4ebe433e6b5075d25bbf24
---

# Verify T-031: FAIL

## Summary
Threshold logic is right (wall > 0.5*budget; exactly 50% passes, just over fails, tested), failing tests still exit 1 with a distinct FAILED line, scope is the 3 listed files, stdlib only, 42 measure-tool tests run in 0.01s with the real suite mocked out, and the after section of timings.txt was captured at 3cf3751 on base 809bc6c (T-026..T-029 merged, T-030 not), before section byte-identical. FAIL because a bad --config does not exit 2: a missing path silently disables the budget check and exits 0, malformed TOML and a non-numeric budget crash with exit 1, the same code as over budget. Reviewer R1 rerun (yanf check --json, no T-030 overlap): 63.80/63.37/59.69s, median 63.37s > 60s, which agrees that T-032 is needed.

## Findings
- [medium] tests/timings.py:61-67 read_budget/main: a bad config does not exit 2. --config to a missing file returns None, so the budget check is skipped and the run exits 0 after the full suite (a typo silently passes the scratch-copy check). Malformed TOML raises an uncaught TOMLDecodeError, and budget_seconds = "120" raises a TypeError in over_budget only after the whole suite has run; both exit 1, which can't be told apart from over budget or a failing test. Validate the config before prepare() and the run, and call parser.error (exit 2) for a missing file, bad TOML or a non-numeric, bool or non-positive budget. Add tests for each case.
- [low] tests/timings.py:70 over_budget: budget_seconds = 0 or a negative value is reported as OVER BUDGET (exit 1) instead of as a config error. Folds into the fix above.
- [low] AC1 not met as written: timings.py on the repo config gives 60.6s and exits 1, not 0 on the sped-up suite. That follows from the R1 miss and is disclosed. Recheck after T-032.
- [nit] tests/timings.py:78 format_over_budget: near the line it prints 'wall time 60.0s is over 50% of ... (60s)' for 60.04s. Use 2 decimals.
- [info] R1 was measured without T-030 merged. Reviewer runs had load before/after of 0.79/1.57, 1.57/1.59 and 1.59/1.30, with 0 T-030 python processes sampled every 2s. The spread of 59.7 to 63.8s straddles 60s, so T-032 is needed but the margin is small. The CI run link is still pending.

## Review Guide

- tests/timings.py: read_budget and main(), the order of config read vs prepare/run and the exit codes for a bad --config
- tests/test_measure_tools.py: TimingsMainTest mocks prepare/load_suite and injects the clock; add bad-config cases there
