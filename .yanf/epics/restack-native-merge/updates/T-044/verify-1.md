---
task: T-044
result: FAIL
created: 2026-12-07T21:21:58Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/restack-native-merge/updates/T-044/check.json
checks_passed: true
unchecked: false
commit: affd26a514b0323db08fcf21a1ae29f0335217882e749aef02d03a811b6479cd
---

# Verify T-044: FAIL

## Summary
13 of 14 acceptance criteria proven by tests at affd26a; check ok (94.13s of 120s, clean). The sync code is correct by reading and by a scratch probe, but the strict clean check that stops the hard reset from discarding local work (restack.py:269) has no test: removing it fails nothing in the suite. This task is rated high for exactly that harm, and the suite already tests the same dirtied-after-the-up-front-check window for the fast-forward (test_forge_restack.py:702). One added test in tests/test_forge_restack.py (in scope) closes it. Scratch probe evidence: patching _check_worktrees out and dirtying B (uncommitted and untracked) gives needs-person, file kept, no reset; with is_clean_strict forced true the same run syncs and discards the uncommitted edit.

## Findings
- [medium] plugins/yanf/lib/yanf/forge/restack.py:269 — no test fails when the is_clean_strict guard before the reset is removed; dirty worktrees are only caught earlier by _check_worktrees (restack.py:344, which uses fail-open is_clean and skips worktrees not yet created). Fix: in RestackSyncTest, rewrite B on origin, dirty B's worktree (one uncommitted, one untracked subtest), patch restack_mod._check_worktrees as test_forge_restack.py:702 does, and assert exit 1, needs-person, file content kept, local tip unchanged, no reset call, nothing sent.
- [low] plugins/yanf/lib/yanf/forge/restack.py:272 — the hard reset can overwrite an ignored file at a path the rewritten commit tracks; is_clean_strict doesn't report ignored files. Note it in the docstring or check with git status --ignored for paths in the target tree; acceptable as a follow-up.
- [low] plugins/yanf/lib/yanf/forge/restack.py:276-284 — the reset-failed message and the couldn't-be-put-back message are untested; the task's Technical Notes accept review-only coverage. Reviewed: both raise needs-person naming the worktree.

## Review Guide

- plugins/yanf/lib/yanf/forge/restack.py:261-270 (_sync preconditions): GitHub driver only, true divergence, local tip equals the pre-fetch remote-tracking sha or the PASS verify commit, worktree strictly clean. Judge whether these together guarantee every local commit was already on origin, since this is the only new place a branch moves.
- plugins/yanf/lib/yanf/forge/restack.py:271-284 (the reset and put-back): hard reset to origin's sha, then HEAD and cleanliness re-checked, else reset back to the old tip and needs-person. Ignored files are not protected.
- plugins/yanf/lib/yanf/forge/restack.py:78-80 and 349-358 (_remote_tracking): the shas are read after _check_worktrees and before any fetch; worktrees share refs/remotes, so the order matters. Any later code that fetches earlier in run() would silently widen the sync.
- plugins/yanf/lib/yanf/forge/restack.py:231-247: after a sync, sending to origin stays unforced and retarget logic is unchanged; no gh stack command is called.
