---
task: T-032
result: PASS
created: 2026-12-04T03:56:14Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-032/check.json
checks_passed: true
unchecked: false
commit: cd8b92a47877fb07b6c9dcd43141f860404049b8b2e0c8a8efc31ab4c8e88a34
---

# Verify T-032: PASS

## Summary
Re-review at cd8b92a: both blocking findings fixed. Test file 1.18-1.49s on 3.13 (3 runs) and 1.19s on 3.11, under the 2s criterion. Empty discovery now exits 1 ('FAIL: no tests discovered'). Masking checked: replacing each of the 10 failure-mode modules in FailureModesTest with a passing one makes that mode's own test fail (plus the exact-count test), so the shared run doesn't hide a mode. Injections rerun on the new runner: os._exit(0) mid-module and in tearDownModule both exit 1 naming the module. yanf check with the runner (clean clone): 26.7s, ok. Earlier this review: median of 3 33.8s, ids identical to serial, ledger 0 findings, hang bounded by timeout_seconds with no orphans. Check evidence at cd8b92a passes; yanf.toml is the one line; plugins/ and CI untouched; stdlib only. Both earlier lows fixed (modules named by their file; FAIL: headings).

## Findings
- [low] tests/parallel.py:371 — the 'done' half of finish()'s rule has no test. Mutating it to 'if proc.exitcode != 0:' leaves all 27 tests passing; only a worker that exits 0 after every result was sent (os._exit(0) in tearDownModule or tearDownClass) depends on it. I checked by hand that the runner fails that case today. Add a failure-mode module with os._exit(0) in tearDownModule.

## Review Guide

- tests/parallel.py:299-373 run() and finish(): a worker passes only if it sent 'done' and exited 0. This is the rule that fails a dying worker; the 'done' half is untested (see the low finding).
- tests/parallel.py:201-210 and 352: the parent-watch is the only bound on a hang. yanf check's timeout kills sh -c and the runner notices. Verified with an injected hang (failed at 46s, no orphans).
- tests/parallel.py:177-183 and 242-246: fixture-skip accounting is the one path where a discovered id counts without a stop event, and it relies on the worker's own claim.
- yanf.toml:80 (commit c2421b8): the gate switch, for a person to decide. Reverting that commit alone restores serial discovery; CI is unchanged.
