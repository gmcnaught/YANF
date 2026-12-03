---
task: T-008
result: FAIL
created: 2026-12-03T00:30:42Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-008/check.json
checks_passed: true
unchecked: false
---

# Verify T-008: FAIL

## Summary
Round 2. QA: 46 tests cover every acceptance criterion and none fails; the check is a fresh PASS. The 136s suite time belongs to T-012. All three round-1 must-fixes hold, with tests. (1) Every merge is pinned with -c branch.<b>.mergeOptions=, and the result is verified: parents [before, onto], no MERGE_HEAD, a clean tree, and the tree merge-tree computes. --no-commit, --squash, -s ours, -X ours and the fast-forward path are all tested. (2) A local-only commit must be a merge of origin/<onto> whose tree equals merge-tree's. (3) A missing head or a fork, or a host that doesn't say, is needs-person. The owner-approved _merge allowlist entry is narrow. FAIL on one medium the harness engineer raised, which I reproduced. While restack.json exists, a conflicted local merge is accepted whatever its tree holds. A resolution that also adds an unrelated smuggled.txt was pushed to B's already-reviewed pull request with exit 0. forge open no longer pushes an in-pr task, so restack is the only YANF path to that branch. The fix is a few lines and a test.

## Findings
- [medium] plugins/yanf/lib/yanf/forge/restack.py:389-390 — When resolving, any conflicted local merge passes, whatever its tree holds. Reproduced: a resolution that also adds smuggled.txt is pushed, exit 0. Fix: run git merge-tree --write-tree --name-only --no-messages p1 p2, which gives the expected tree and then the conflicted paths. Require git diff --name-only <expected> <commit> to be a subset of those paths. Take the paths from merge-tree, not from restack.json, which an agent can write with Bash. Add a test with an extra file in the resolution.
- [low] plugins/yanf/lib/yanf/forge/restack.py:343,366 — The fast-forward path can reach _undo's reset --hard without re-checking that the worktree is clean (_merge does check). Edits made after _check_worktrees could be lost. Check is_clean before the --ff-only merge.

## Review Guide

- restack.py:372-390 _catch_up and _local_commit_problem: the only gate on what restack pushes to another task's reviewed branch. Confirm that a person's resolution can change only the conflicted paths.
- Permission reach: once this merges, any agent allowed Bash(yanf *) can push merge commits to other tasks' branches without a prompt. A person should accept that explicitly.
- tests/test_forge_drivers.py:505 ALLOWED_NAMES: the owner-approved exception ('allow restack merge'). Keep it to exact (file, name) pairs.
