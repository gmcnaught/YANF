---
task: T-023
result: PASS
created: 2026-12-03T17:19:58Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-023/check.json
checks_passed: true
unchecked: false
commit: ddd8f8bacd1ab3b1e343c38db6e2db2b700b8ab6fb43f884f3271080400d0d89
---

# Verify T-023: PASS

## Summary
Tools measure what R1/R2(a)/R10 need. My independent capture of base cc7c068 on 3.13 (clean clone, tool files only) matched tests/baseline/coverage.txt exactly: 8,682 items, 0 lost / 0 gained both ways, so the capture is deterministic. compare exits 1 and lists a deleted item; timings.py exits 0 on pass, 1 on a scratch failure+error; 3.11 capture exits 2 with a clear 'needs Python 3.12+ (sys.monitoring); this is 3.11' message, compare works on 3.11. Import-time lines (AST count ~930 L items at module/class level) make the set order-independent and cannot mask a function-body or branch item; they could only drop if a lib module stops being imported in-process, which is a real loss. test_measure_tools: 26 tests, 0.07s on 3.11 and 3.13, no real suite or sys.monitoring. Stdlib only; diff is the 5 scoped files, nothing under plugins/ or yanf.toml.

## Findings
- [low] tests/coverage_diff.py:107-109 — a missing or malformed BEFORE/AFTER file raises an uncaught exception (exit 1, traceback), the same code as 'items lost'; catch OSError/ValueError and exit 2 with a message so a broken input isn't read as a coverage regression.
- [low] tests/coverage_diff.py:187-188 — capture writes OUT before checking the suite result, so a failing run aimed at tests/baseline/coverage.txt overwrites the committed baseline; write only on success, or to OUT after the check.
- [low] AC2 — the 8,682 vs 7,858 difference is explained in the module docstring but should also go in the verify report as the AC asks; ~930 module/class-level L items in the baseline account for it (PRD's per-test capture only saw import lines of lazily imported modules). trackers/base.py has 0 items because nothing imports it.

## Review Guide

- tests/coverage_diff.py Recorder: LINE DISABLE + BRANCH kept, started before discovery; check you accept import-time lines in the R2(a) set (they make the baseline order-independent).
- tests/baseline/coverage.txt: branch items carry 3.13 bytecode offsets; later after-captures must be on 3.13 (compare only warns on a minor mismatch).
- tests/timings.py: no budget exit yet (R10's 50% rule is deferred to T-031).
