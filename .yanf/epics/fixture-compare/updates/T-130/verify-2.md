---
task: T-130
result: FAIL
created: 2026-12-09T19:44:29Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/fixture-compare/updates/T-130/check.json
checks_passed: true
unchecked: false
commit: 669f5831c78a167d744aacc2d1b381eeffbffd14b82dbe033d595021d4c12ca8
---

# Verify T-130: FAIL

## Summary
Re-verify at 669f583: check.json PASS (clean tree); 19 in-process tests pass; script 220 lines (limit 260). All five earlier findings and the T-131 pass-rate finding are fixed. 45 hostile-input probes (wrong types at every level SHAPE covers, NaN/Inf/1e200/5000-digit numbers, non-object top level, 100k-deep nesting, bad UTF-8, duplicate cases, exit 2 under --json) each give exit 1 or 2 with a named reason and strict JSON on stdout. AC1-AC7 are proven by named tests. FAIL on one medium finding: when the two sides differ only by a grader definition key that is null on one side and absent on the other, the refusal path ends in a StopIteration traceback with no named reason and empty stdout under --json, the same class of failure as the earlier medium finding. No qa suite in [feedback].

## Findings
- [medium] [correctness] plugins/yanf-sdlc/skills/compare/side_by_side.py:92 — next() without a default raises StopIteration when the two grader definitions differ only by a key present as null on one side and absent on the other (va != vb, yet every va.get(k) == vb.get(k)). Probe: a's graders[0] definition gets extra: null; result is an uncaught traceback, exit 1 from the interpreter, no named reason, empty stdout under --json. Plausible when the sides come from different Claude Code versions that serialize optional keys differently. Fix: compare with a sentinel (k in va) != (k in vb) or give next() a default, or decide that null and absent are the same; add a test row.
- [low] [correctness] side_by_side.py:57 — schemaVersion true or 1.0 is accepted as 1 (True == 1). Fix: also require type(...) is int.
- [low] [correctness] side_by_side.py:73,125 — duplicate grader names within a case are accepted; definitions() keeps the last, the report shows one row, and pass_rate merges both results. Refuse it as for duplicate cases.
- [low] [correctness] side_by_side.py:89-90 — a NaN weight (or any NaN in a definition) that is the same on both sides is refused as differing, since NaN != NaN; DEFINITION fields are outside SHAPE. The message is misleading; refusing NaN there by name would fix it.
- [low] [contract] side_by_side.py:196 — --json is detected by exact token, so --json=1 gives a text usage error on stderr and no JSON (exit 2), and --help --json prints help text. Document it or detect the prefix.

## Review Guide

- side_by_side.py:88-93 same_suite: decide whether a definition key that is null on one side and absent on the other is a different suite or the same; the fix for the medium finding depends on that choice.
- side_by_side.py:123-127 pass_rate: the denominator is all runs; a run with no result or scored: false counts as not passed (from T-131's review). scored: false is still unobserved in any sample.
- side_by_side.py:22 MODELS: model and judgeModel are looked up by guessed names; the T-128 sample records neither, so a model difference between sides isn't detected until a real file shows the field.
- side_by_side.py:59-60: a partial side missing a case is refused by the same-suite rule rather than reported as partial; T-134's skill will hit this when a cost ceiling cuts a run.
