---
task: T-041
result: PASS
created: 2026-12-07T02:32:36Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/forge-open-fixes/updates/T-041/check.json
checks_passed: true
unchecked: false
commit: 7da797770aaa19e3467846195d0e3340d67f7b6971d66e704b70465b21370311
---

# Verify T-041: PASS

## Summary
Re-verified at 7da7977 (whole-task diff b0b0801...7da7977). yanf check PASS at 7da7977 (78.4s of 120s, clean tree); I re-ran the forge open modules and all 140 tests pass. Every acceptance criterion has a passing test; criterion 7 now runs end to end for an extra branch, another trunk, the task under its ancestor and ancestors out of order. All three earlier mediums are closed. _in_worktree refuses a path that resolves to the control checkout before reading the worktree list, and refuses one where git rev-parse --show-toplevel doesn't resolve to the worktree; tests cover a deleted .git file (an ancestor's end to end, the task's own by a direct call) and a symlink to the control checkout on the task's branch. New tests cover a missing worktree with no local branch (worktree.create not called, no branch made), add raising after moving a branch (the local change wins) and raising without one (auth kept), a directory that's gone, and a detached HEAD. The local ref guard now records a detached HEAD's sha and its test shows a move is caught. _worktrees' new return shape has no callers outside open.py. Scope is still the listed files; chained and GitLab tests are unchanged; risk stays high.

## Findings
- [low] plugins/yanf/lib/yanf/forge/open.py:497-504 — a worktree .git file rewritten by hand to point at the main git dir would pass both the listing and the --show-toplevel check while git there uses the control checkout's HEAD. It's untested. Comparing git rev-parse --absolute-git-dir with the worktree's admin dir would close it; the local ref guard would catch a control-checkout switch afterwards.
- [low] tests/test_forge_open_stack.py:539-540 — the in_worktree helper's docstring says an open can't reach the task's own broken worktree. That holds only in the test project: in a real project .yanf/worktrees/ is gitignored, step 2 passes, and _stack's first _in_worktree call refuses before any gh stack command. No end-to-end test runs this with a clean control checkout. Reword the docstring, or add the .gitignore and test it end to end.
- [low] plugins/yanf/lib/yanf/forge/open.py:601-618 — the local ref guard doesn't snapshot tags or refs/remotes, and doesn't see a worktree switched between _in_worktree and the first snapshot. gh-stack v0.3.0 isn't known to do either.
- [low] tests/suite_ledger.py — check isn't part of yanf check and its baseline predates the epic, so it says nothing about this change.

## Review Guide

- plugins/yanf/lib/yanf/forge/open.py _in_worktree: the boundary that keeps gh stack init/add out of the control checkout is now the listing, the branch, and --show-toplevel resolving to the worktree. Decide whether the hand-rewritten .git file case also needs an --absolute-git-dir check.
- plugins/yanf/lib/yanf/forge/open.py _record/_join: init/add write the gh-stack record in git's common dir, and it isn't rolled back when YANF refuses afterwards (intended by the PRD). Check that the needs-person messages tell an owner enough to correct it.
- plugins/yanf/lib/yanf/forge/open.py _view/_parse_view/_stack_problem: built on gh-stack v0.3.0 manual probes only. trunk is read as a string, and view exit 2 is taken to mean 'in no stack'. The owner's run against real gh stack in a scratch repository is the only check of either.
- plugins/yanf/lib/yanf/forge/open.py:209-221: the remote-ref snapshot now spans init/add as well as submit, and a moved ref wins over any earlier failure. The message no longer names submit.
