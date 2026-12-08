---
task: T-145
result: FAIL
created: 2026-12-08T22:05:06Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/variants-decisions/updates/T-145/check.json
checks_passed: true
unchecked: false
commit: 90f413e15d48087c63d0b4bd8dbf48b67f161678b389603ae42288ce535d8122
---

# Verify T-145: FAIL

## Summary
Every acceptance criterion is proven at 90f413e and no high finding stands; FAIL on one confirmed medium: run from inside the worktree, the kept note prints a command that deletes hidden untracked files, the loss this task exists to prevent.

## Findings
- [medium] plugins/yanf/lib/yanf/worktree.py:283 — the caller-inside check returns before the uncommitted check at line 287, and its note (line 285; also docs/cli.md:145) says to run a plain worktree removal. Reproduced in a scratch repository: status.showUntrackedFiles=no, an untracked file, remove() called from inside: kept; running the printed command then exits 0 and deletes the file. Fix: check uncommitted first, or put -c status.showUntrackedFiles=all in the printed command and the docs; add a test.
- [low] docs/cli.md:137 — says the command's side effects say why a worktree is kept, but forge restack drops them (forge/restack.py:117 and 216, unchanged and out of scope), so the note is not shown on that path to done. Narrow the wording.
- [low] plugins/yanf/lib/yanf/worktree.py:262 — a stale registration (worktree directory deleted by hand, then a plain directory made at the same path) counts as registered, so the removal fails with git after the status is saved, instead of a kept note. Nothing is deleted; same exit as before the change.
- [low] plugins/yanf/lib/yanf/worktree.py:274 — a nested worktree whose directory is already gone but is still registered keeps the outer worktree, with a note naming a directory that does not exist.

## Review Guide

- plugins/yanf/lib/yanf/worktree.py remove(): the order of the checks, caller-inside against uncommitted, and the command its note prints.
- plugins/yanf/lib/yanf/worktree.py _repository_inside(): any repository in an ignored directory keeps the worktree, so a project whose dependency tool checks out git repositories inside the tree keeps every task worktree; confirm that cost is wanted.
- Not covered: files edited under git's assume-unchanged flag are invisible to status and were still deleted in a scratch run; the submodule case was read, not run.
