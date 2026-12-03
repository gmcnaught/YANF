---
task: T-016
result: PASS
created: 2026-12-03T02:53:31Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-016/check.json
checks_passed: true
unchecked: false
---

# Verify T-016: PASS

## Summary
All 7 acceptance criteria proven by tests/test_check_evidence.py (13 tests) and a live run: yanf check --task T-016 with the worktree engine recorded head=a2adb3c (the branch tip), branch yanf/guardrails-push-verify/T-016, clean=true, full suite 55s of 120s. The three harness-engineer fixes hold, each confirmed by mutation: ignoring status's return code (head_state and tracked_changes) is killed by test_status_failure_gives_null_clean; dropping the timeout/missing-git catches is killed by the timeout and missing-git tests; dropping the tracked-files compare is killed by test_head_is_null_when_the_checks_change_tracked_files. 9 of 11 mutants killed; the 2 survivors are equivalent or harmless. Diff stays in scope; risk high is right, no higher.

## Findings
- [low] plugins/yanf/lib/yanf/cli.py:373 — a check that changes tracked files (or moves HEAD) and restores them before it ends isn't detected. Not blocking: the check commands come from the project's yanf.toml and the code at that commit, so arbitrary check code could equally skip tests; head equality can't prove that. To intake.
- [low] plugins/yanf/lib/yanf/cli.py:373 — the 'tracked is None' branch (git status failing before the run) is untested; removing it survives. Harmless today because clean is then also None and T-019 needs clean: true. A one-line test would pin it.

## Review Guide

- plugins/yanf/lib/yanf/cli.py cmd_check: the head-nulling condition is what T-019 and T-020 bind to; confirm null-on-any-doubt is the semantics you want.
- plugins/yanf/lib/yanf/worktree.py head_state: any git failure gives null fields; T-019 must treat clean None as not clean (it accepts only true).
- Residual: a check that edits tracked files and restores them is not caught; decide whether that belongs in intake.
