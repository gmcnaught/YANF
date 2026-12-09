---
task: T-174
result: PASS
created: 2026-12-09T00:32:14Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/variants-decisions/updates/T-174/check.json
checks_passed: true
unchecked: false
commit: 760818329fdd7fdf33b2897ebb1cb072b9f4baec9a4aa2241a2ea03e85746de4
---

# Verify T-174: PASS

## Summary
Criteria 1-4 hold at 7608183; criterion 5 (the pull request's test workflow) is pending. With an empty HOME and no system settings: 29 of 29 in the file, 1205 of 1205 in the full suite. Normal environment: 29 of 29, and the recorded check passed. Criterion 1's command as written fails on import with or without this change, so it was run through discover. Not run: the failure on origin/main, because the live hook denied exporting it.

## Findings
- [low] .yanf/epics/variants-decisions/T-174.md — criterion 1's command, python3 -m unittest tests.test_worktree_remove, fails with No module named 'helpers' unless PYTHONPATH=tests is set. The import predates this change. Fix the wording: python3 -m unittest discover -s tests -p test_worktree_remove.py
- [low] tests/test_worktree_remove.py:205 — the commit in the clone still follows other user-level settings such as commit.gpgsign (the template turns signing off only in its own repository), so it could fail on a machine that signs by default. CI is unaffected; outside the criteria, which cover identity only.

## Review Guide

- GitHub test workflow: confirm both Python jobs pass on the pull request. This is the only direct proof of the CI fix, since the failure on main was not reproduced in this review.
- tests/test_worktree_remove.py:48 git_env: rebuilt on every call so the GIT_CONFIG_GLOBAL patch in no_untracked still reaches git; check that it stays a function and not a module constant.
