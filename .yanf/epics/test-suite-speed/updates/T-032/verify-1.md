---
task: T-032
result: FAIL
created: 2026-12-04T03:41:51Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-032/check.json
checks_passed: true
unchecked: false
commit: dca4b372b43d9a5ae85274900e628b1e57f2bfef233eeb77e854da06a451d05b
---

# Verify T-032: FAIL

## Summary
Runner is sound and the gate holds on every failure injection I tried (os._exit(0) mid-module and in tearDownModule, sys.exit, forked child exit, a hanging module under yanf check timeout_seconds=45: check failed at 46s, no orphans). Reproduced: yanf check with the runner (clean clone of dca4b37) 33.81/34.08/31.58s, median 33.81s, all ok; serial discover 668 OK in 99.5s with ids identical to the runner's 668; runner OK on 3.11 and 3.13; ledger check 0 findings; yanf.toml diff is the one [feedback] test line with an inline comment; .github and plugins/ untouched; stdlib only. FAIL on two points: the test file's 2s criterion is contradicted (2.2-3.2s), and an empty discovery passes where serial discovery fails.

## Findings
- [high] tests/test_parallel_runner.py — AC 'the file runs in under 2s' is contradicted: 2.24-2.29s on 3.11 and 2.55-3.03s on 3.13 (3 runs each). The overrun comes from the failure-mode tests the harness review asked for, and under the runner the file is one parallel job, so the intent (nothing slow, never the real suite, <=2 workers) holds. A reviewer can't waive a criterion: either a person amends it (recommended, e.g. under 4s) or the file is trimmed under 2s.
- [medium] tests/parallel.py:421-430 — when discovery finds no tests the runner prints 'Ran 0 tests' / OK and exits 0; serial 'unittest discover' exits 5 (NO TESTS RAN) on 3.12+, so yanf check fails today. Switching the gate loosens it for an empty or mis-pointed tests/ dir. Fix: exit 1 with a 'no tests discovered' line when total == 0, with a test.
- [low] tests/parallel.py:250 — Outcome.discovered is a dict keyed by job.module, taken from type(first).__module__ (jobs(), line 101). If a module ever imports a TestCase that has test methods (test_hooks_gitconfig already imports PushHookCase, which has none today), two jobs share a key and one module's ids silently drop out of the missing check. DiscoveryTest catches it for the real suite (module-prefix and unique-id asserts), so low; a guard in run() that fails on duplicate module keys would close it.
- [low] tests/parallel.py:376-386 — CRASH and MISSING lines don't match check.py's _FAIL_LINE pattern, so yanf check's summary shows only 'FAILED (missing=.., crashed=..)'; the names are in the 20-line tail. Consider wording such as 'FAIL: worker for X died' so the summary names the module.

## Review Guide

- tests/parallel.py:299-361 run() and finish(): a worker passes only if it sent 'done' and exited 0; this is the rule that turns os._exit and signals into a failed run. Check you agree with it.
- tests/parallel.py:201-210 and 340: the 0.2s parent-watch is how yanf check's timeout (it kills sh -c) stops the runner and workers; it relies on getppid changing. Verified with an injected hang, but it's the run's only bound on a hang.
- tests/parallel.py:177-183, 230-234: the one path where a discovered id counts without a stop event (SkipTest in setUpClass/setUpModule), based on the worker's own claim.
- yanf.toml:80 (commit c2421b8): the gate switch. A person decides it; reverting that commit alone restores serial discovery. CI is unchanged.
- tests/test_parallel_runner.py: decide whether to amend the 2s criterion.
