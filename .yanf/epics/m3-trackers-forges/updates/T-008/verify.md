---
task: T-008
result: PASS
created: 2026-12-03T00:42:58Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-008/check.json
checks_passed: true
unchecked: false
---

# Verify T-008: PASS

## Summary
Round 3. QA: every acceptance criterion is proven by test_forge_restack (126 tests across restack and drivers pass). The check is a fresh PASS; the 147s suite time belongs to T-012. The round-2 must-fix is closed. Conflicted paths now come from git merge-tree --write-tree --name-only -z, not restack.json, and a resolution may differ from merge-tree's result only in those paths. My round-2 probe, a resolution that also adds an unrelated file, now returns needs-person and pushes nothing, while a clean resolution still passes. The low is closed too: the worktree is re-checked before the fast-forward, so _undo can't discard edits. The round-1 fixes still hold: merge options are pinned, results are verified, and own-repository PRs are checked. The c9a000a rename is fine: _plain_result computes a tree, adds no capability, and the name is accurate. The diff justifies the high rating.

## Findings
- [low] plugins/yanf/lib/yanf/forge/restack.py:416-423 — By design, a resolution may change anything inside a conflicted file, not just the conflict hunks. That is acceptable, but restack still pushes such a change to an already-reviewed pull request with no re-review. Consider sending a restacked PR whose resolution was a person's back to review.
- [low] tests/test_forge_drivers.py:505 — The merge|push name ban now forces renames of tree-computing helpers too (_expected_merge to _plain_result). It's harmless, but if more helpers are renamed, the rule should say whether it covers helpers or only drivers.

## Review Guide

- restack.py:372-423 _catch_up and _local_commit_problem: the only gate on what restack pushes to another task's reviewed branch. A resolution is limited to merge-tree's conflicted paths; edits inside those files are trusted.
- Permission reach (Technical Notes): after merge, any agent allowed Bash(yanf *) can push merge commits to other tasks' branches without a prompt. A person should accept that explicitly.
- restack.py:70-92: the parent moves to done on the host's word (merged, own head, same repository, expected base). Try one run against a real repository before relying on it.
- tests/test_forge_drivers.py:505 ALLOWED_NAMES: the owner-approved exception ('allow restack merge'), kept to exact (file, name) pairs.
