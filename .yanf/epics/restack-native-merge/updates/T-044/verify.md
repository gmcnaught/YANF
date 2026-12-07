---
task: T-044
result: PASS
created: 2026-12-07T21:24:59Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/restack-native-merge/updates/T-044/check.json
checks_passed: true
unchecked: false
commit: 1c619c82788685a7d164c5a7f00e89f5a2b28ab225e50f8740e4ddcd7e1d3902
---

# Verify T-044: PASS

## Summary
All 14 acceptance criteria proven at 1c619c8. Delta since affd26a is one test (RestackSyncTest.test_a_worktree_dirtied_after_the_up_front_check_is_not_synced); production code unchanged, so the harness-engineer review at affd26a stands for the restack change and covers that criterion. The new test passes at HEAD and fails on a scratch copy with the is_clean_strict guard in _sync removed (the sync runs and discards the uncommitted edit). check ok at 1c619c8, clean, 93.26s of 120s. The earlier medium is resolved.

## Findings
- [low] plugins/yanf/lib/yanf/forge/restack.py:272 — the hard reset can overwrite an ignored file at a path the rewritten commit tracks; is_clean_strict doesn't report ignored files. Note it in the docstring or check ignored paths in the target tree; follow-up.
- [low] plugins/yanf/lib/yanf/forge/restack.py:276-284 — the reset-failed and couldn't-be-put-back messages are untested; the task's Technical Notes accept review-only coverage. Reviewed: both raise needs-person naming the worktree.

## Review Guide

- plugins/yanf/lib/yanf/forge/restack.py:261-270 (_sync preconditions): GitHub driver only, true divergence, local tip equals the pre-fetch remote-tracking sha or the PASS verify commit, worktree strictly clean. Judge whether these together guarantee every local commit was already on origin; this is the only new place a branch moves.
- plugins/yanf/lib/yanf/forge/restack.py:271-284 (the reset and put-back): hard reset to origin's sha, HEAD and cleanliness re-checked, else reset back to the old tip and needs-person. Ignored files are not protected.
- plugins/yanf/lib/yanf/forge/restack.py:78-80 and 349-358 (_remote_tracking): shas read after _check_worktrees and before any fetch; worktrees share refs/remotes, so any later fetch moved earlier in run() would silently widen the sync.
- plugins/yanf/lib/yanf/forge/restack.py:231-247: after a sync, sending to origin stays unforced and retarget logic is unchanged; no gh stack command is called.
