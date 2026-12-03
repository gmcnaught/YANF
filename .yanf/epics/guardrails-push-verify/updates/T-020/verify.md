---
task: T-020
result: FAIL
created: 2026-12-03T06:08:26Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-020/check.json
checks_passed: true
unchecked: false
commit: 0db252229c81969cbc4a097e4dd7c270722f0b122bfdd04390fa1f6e54eb5f15
---

# Verify T-020: FAIL

## Summary
Local-tip binding, ls-remote failure codes, no-origin and non-git paths are correct and well tested: 15 mutations all killed, including get-url (M1), duplicate exact-ref lines (M2) and origin cwd (M3), so 0db2522's fixes hold. open.py is a reorder plus docstring; reverting it fails the unchanged test_dirty. Legacy done/in-pr tasks still advance, validate and reopen. FAIL: the origin rule (absent or equal to V) blocks rework on an open PR for good.

## Findings
- [high] plugins/yanf/lib/yanf/lifecycle.py:212-213 — after forge open has pushed V1, a review-fix loop (in-pr -> in-progress -> commit -> check -> in-verify -> PASS at V2) can never re-enter in-pr: origin is at V1, an ancestor of V2, so both 'advance in-pr' and 'forge open' refuse not-verified, and the way back in the message loops. Reproduced in a scratch copy. This follows PRD R13 to the letter, so it's a spec gap and a regression from today's fast-forward push. The owner decides; the likely fix is to also accept origin at an ancestor of V (local 'git merge-base --is-ancestor'; an unknown object refuses), with a test.
- [low] plugins/yanf/lib/yanf/lifecycle.py:205 — the message reads "verify report is for none recorded"; reword it, e.g. "records no commit".
- [low] an in-pr task with no pr and a report from before this change is now refused by 'forge open' (not-verified, and the way back works). This matches R13 but isn't in the PRD's list for old reports; note it in docs/cli.md.

## Review Guide

- lifecycle.py _check_verified_commit: the origin comparison (theirs != v) is the decision point for rework on open PRs
- forge/open.py:71-83: the dirty check now runs before _preconditions, so local refusals come before ls-remote
