---
task: T-037
result: PASS
created: 2026-12-07T00:50:43Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/forge-open-fixes/updates/T-037/check.json
checks_passed: true
unchecked: false
commit: 089d5abbfd6ec7298dd5623ecdf576c2905d25024fcc519c0e38081527e9c1db
---

# Verify T-037: PASS

## Summary
All seven acceptance criteria met at 089d5ab. Diff touches only tests/doubles.py and new tests/test_doubles.py. check passed (728 tests, 54s of 120s budget). test_doubles also passes (34/34) under the default symlinked macOS TMPDIR, so AC3 holds with the path tempfile returns. calls()/all_calls() output, the unscripted message and git passthrough are unchanged; the parser is now strict (a damaged log raises ValueError). No other code parses calls.log. Harness-engineer findings weighed: the NUL-end check is redundant, not a vacuity path (with it mutated to a bare pop, a log cut inside --force-with-lease still raises at :232). The unresolved-path hazard in calls_with_cwd is real but in spec, so it is to be enforced in T-041/T-042.

## Findings
- [low] tests/doubles.py:251-255 — calls_with_cwd returns resolved paths; assertNotIn((argv, path), ...) with an unresolved path (/var vs /private/var) passes vacuously under the default macOS TMPDIR, the same class of bug that fails 5 tests on main. Within the AC; a helper that resolves its argument (e.g. calls_in(cli, cwd)) would remove the trap for T-041/T-042.
- [low] tests/doubles.py:224-225 — the 'log ends with NUL' branch has no test, but it is redundant: replaced with a bare fields.pop(), a log cut mid-argument still raises via the argc check at :232 (verified in a scratch copy). A fourth damaged-log case cut inside an argument would pin the message; no vacuous-pass risk.
- [low] tests/doubles.py:104-105 — a failing sh snippet is ignored (documented); tests using sh must assert the side effect happened, not just the response.
- [low] tests/doubles.py:84-85 — the recorded cwd is the process directory, not what git -C/GIT_DIR/GH_REPO target, and a call from a deleted directory records an empty cwd; worth one sentence in the module docstring.

## Review Guide

- tests/doubles.py:251-255 and T-041/T-042: every calls_with_cwd comparison must use os.path.realpath on the expected path, or assertNotIn on the control checkout passes vacuously on macOS; decide whether to add a resolving helper before those tasks build on it.
- tests/doubles.py:84-85, :104-105: the sh side effect runs with the doubles first on PATH; snippets in guardrail tests should call $YANF_TEST_REAL_GIT so no-force-push assertions over calls('git') are not polluted, and should assert the side effect landed since its exit code is ignored.
- tests/doubles.py:218-236: all_calls() now raises ValueError on a malformed log where it used to return a truncated list; a deliberate tightening that every pushes() assertion inherits.
- progress.md: the recorded check ran with a resolved TMPDIR because 5 tests in test_e2e_fixture.py/test_helpers_templates.py fail on main under the default macOS TMPDIR; those need their own fix outside this task.
