---
task: T-031
result: PASS
created: 2026-12-03T21:49:19Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-031/check.json
checks_passed: true
unchecked: false
commit: 6dd41d5089bf4e8418a8482b485253cf0d7819725e97e4d255f5d6889e146b0d
---

# Verify T-031: PASS

## Summary
Re-review at 6dd41d5: the earlier medium finding is fixed. Every config problem now exits 2 with a one-line stderr message naming the file, before prepare() or any test runs. I checked a missing file, a directory, malformed TOML, a string budget, true (bool), -5, 0, nan, inf, a scalar feedback key and a missing budget; all exit 2, including as a real process. Exit 1 is still only for over budget or a failing test, each with its own message. The boundary holds for an int and a float budget (60.0 passes, 60.01 fails). 52 measure-tool tests pass in 0.02s on 3.11 and 3.13 with the real suite mocked out. Scope is still the 3 files, stdlib only, and the check evidence is ok, clean, at 6dd41d5. R1 not re-measured: the earlier reviewer median of 63.37s stands, so T-032 is needed.

## Findings
- [low] AC1 not met as written: on the repo config timings.py exits 1 (60.6s > 60s), not 0. That follows from the R1 miss and is disclosed. Recheck after T-032.
- [nit] tests/timings.py format_over_budget: for 60.01s it prints 'wall time 60.0s is over ... (60s)'. Use 2 decimals.
- [info] R1 measured without T-030 merged. The CI run link is still pending.

## Review Guide

- tests/timings.py: read_budget's ConfigError cases and main() reading the config before prepare(), with return 2
