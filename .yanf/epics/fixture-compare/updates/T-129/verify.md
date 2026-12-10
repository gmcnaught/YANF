---
task: T-129
result: PASS
created: 2026-12-09T19:18:58Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/fixture-compare/updates/T-129/check.json
checks_passed: true
unchecked: false
commit: 8b28661dd10a35587888b0f2767a7b1a28d780136d7c00d034f1ccf92fdb2653
---

# Verify T-129: PASS

## Summary
All six acceptance criteria proven by tests at 8b28661 (check ok, 86 s, clean tree; test_eval_cases.py re-run here: 52 OK). Ledger graders are textkit's with only the PRD path and package directory changed (diff -r confirms); GraderSetTest holds that with negative rows. Planted float error confirmed on Python 3.11, 3.12, 3.14, 3.15 (loop gives 0.6000000000000001; sum() gives 0.6 from 3.12). Scaffold writes only into its cwd and .git; missing-engine row leaves the workspace empty. Diff stays inside scope; low risk holds.

## Findings
- [low] [docs] evals/README.md — examples still name only define-textkit; add define-ledger in a follow-up (out of this task's scope).
- [low] [coverage] evals/define/ledger/prompt.md — no model run yet, so whether the six answers suffice for no-open-questions and the grounded grader is unknown until T-134.
- [low] [correctness] evals/define/ledger/graders/code-untouched-write.md:5 — the pattern counts any file_path with a /ledger/ or /tests/ directory component, so a PRD write would be counted if the eval workspace itself sits under such a directory; inherited from textkit's pattern, harmless with a temp workspace. Anchor to the workspace root if a run shows otherwise.
- [low] [test] tests/test_eval_cases.py:487 — grader_set_differences replaces the package name only before /, | or ); a divergence that uses the package name elsewhere still shows as a difference, so it cannot hide one, but a reworded comment in one case fails the test (by design).

## Review Guide

- tests/test_eval_cases.py:477 grader_set_differences: confirm that setting aside exactly the PRD path and package directory is the comparison rule you want for T-134's cross-fixture scoring.
- evals/define/ledger/graders/code-untouched-*.md: ledger guards ledger/ not textkit/, a deliberate deviation from the task text 'with the PRD path changed'; judge whether that reading is right.
- evals/define/ledger/prompt.md: the answers fix the design (Decimal, ValueError/TypeError cases, exclusions); check they do not over-specify what the define skill should elicit, since the grounded grader (T-131) depends on them.
- evals/define/ledger/repo/ledger/__init__.py:12 total: adds in a loop so the bug exists on 3.12+ where sum() compensates; test_the_error_doesnt_depend_on_the_python_version keeps sum( out.
