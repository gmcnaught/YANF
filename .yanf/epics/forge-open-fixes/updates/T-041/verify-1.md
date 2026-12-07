---
task: T-041
result: FAIL
created: 2026-12-07T02:18:50Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/forge-open-fixes/updates/T-041/check.json
checks_passed: true
unchecked: false
commit: 8c07eefcd0f60cc8a8dad37344222255667795953407cd1704dcf6fa41760eb3
---

# Verify T-041: FAIL

## Summary
All 17 acceptance criteria have a passing test (yanf check PASS at 8c07eef, 70.7s; the two forge open modules pass, 128 tests). FAIL on one medium correctness gap in the guard this high-risk task exists to provide: _in_worktree accepts a worktree that git lists as prunable (its .git file is gone). Git run in that directory resolves to the control checkout, so gh stack view/init/add act on the control checkout's repository and HEAD while the logged cwd is the worktree. Reproduced with real git: worktree list --porcelain still lists the path with its branch and a prunable line, and rev-parse --show-toplevel in it prints the control checkout. In a YANF project .yanf/worktrees/ is gitignored, so step 2's is_clean passes and the run reaches init. The local ref guard sees a switch of the control checkout only after init/add has run. Two test gaps on the same guards (mediums 2 and 3). Scope is the three listed files; chained and GitLab tests are unchanged; risk stays high.

## Findings
- [medium] plugins/yanf/lib/yanf/forge/open.py:468-490 — _in_worktree trusts the listed path, not the repository git resolves there. A prunable entry (its .git file is gone) is still listed on its branch, and git in that directory resolves to the control checkout, so init/add run against the control checkout and can switch its branch before the local ref guard reports it. Fix: require git -C <path> rev-parse --show-toplevel to resolve to <path>, or reject entries with a prunable line, and add a test that deletes the worktree's .git file and asserts needs-person with no init/add.
- [medium] plugins/yanf/lib/yanf/forge/open.py:472 — the key != realpath(root) clause is the only refusal when the worktree path resolves to the control checkout (a symlink) and the control checkout is on the owner's branch. tests/test_forge_open_stack.py:466 mocks an unlisted path, so the later checks refuse anyway and removing the clause passes every test. Add a symlink-to-root test with the control checkout on the task's branch.
- [medium] plugins/yanf/lib/yanf/forge/open.py:477-478,593-597 — two guard rules have no test: a missing worktree whose branch doesn't exist locally (without this check worktree.create would make a new branch from base and init would record it), and the local ref comparison when stack_init/stack_add raises (auth, unreachable) instead of exiting non-zero. Add one test for each.
- [low] plugins/yanf/lib/yanf/forge/open.py:487-490 — no test for a listed worktree whose directory is gone, or for a detached-HEAD worktree (the 'a detached HEAD' refusal).
- [low] plugins/yanf/lib/yanf/forge/open.py:587-640 — local ref guard gaps: a detached HEAD that moves compares None == None, tags and refs/remotes aren't snapshotted locally, and a worktree switched between _in_worktree and the first snapshot isn't seen. gh-stack v0.3.0 isn't known to do any of these; note them, or snapshot each worktree's HEAD sha.
- [low] tests/suite_ledger.py — check isn't part of yanf check and its baseline predates the epic (863 findings), so it says nothing about this change.

## Review Guide

- plugins/yanf/lib/yanf/forge/open.py _in_worktree: whether being listed by git is enough to treat a directory as a worktree, or whether open must also confirm the repository git resolves there (the prunable case above).
- plugins/yanf/lib/yanf/forge/open.py _record/_join: init/add write the gh-stack record in git's common dir and it isn't rolled back when YANF refuses afterwards (intended by the PRD). Decide whether the needs-person messages tell the owner enough to undo the record.
- plugins/yanf/lib/yanf/forge/open.py _view/_stack_problem: built on gh-stack v0.3.0 manual probes only. trunk is read as a string, and view exit 2 is taken to mean 'in no stack' (another usage error would go on to init). The owner's scratch-repo run against real gh stack is the only check of either.
- plugins/yanf/lib/yanf/forge/open.py:209-221: the remote snapshot now spans init/add as well as submit, and its message no longer names submit. Check that a moved ref still wins over every earlier failure.
