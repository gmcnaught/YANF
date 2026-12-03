---
task: T-026
result: PASS
created: 2026-12-03T20:21:58Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-026/check.json
checks_passed: true
unchecked: false
commit: b9d2d4d7f67d4c1b835c4a6f9b5eeb3d69fe8fba34192975a74dfd59e6fe6bb7
---

# Verify T-026: PASS

## Summary
Tests-only condensing of the hook tests; nothing loosened. Reproduced on a plain clone of b9d2d4d (python3.13): ledger check 0 findings (652 tests); coverage compare 8682->8689, lost 0. Each file and class passes alone and in reverse method order, 5 sampled ids pass alone, 0 yanf-* dirs left. Template holds no .git, no .yanf/cache, no hook-errors.log and no absolute paths (carriers empty), so copies can't write back. merge-tree with claude/pensive-tesla-1bkdrq is clean; merged tree: ledger 0 findings, 631 tests OK, 0 dirs left. Hook files about 25.6s->14.9s. A scratch IMPL-only deny on an ALLOWED sed row was caught by both test_hook_runs_no_git passes. plugins/ and yanf.toml unchanged; stdlib only.

## Findings
- [low] tests/test_hooks_push.py:test_hook_runs_no_git — the no-git passes are the only both-caller check for non-AGREE rows (_reentry, sed filters). Accept, no follow-up needed: _git_push_violation and the config rules take no agent_type, the watched wrapper fails if the push check runs a subprocess, and FailClosedConfigTest asserts no hook-errors.log, so a caller-and-git-dependent change would have to add both in _bash, which is visible in review
- [low] tests/test_hooks_push.py, test_hooks_gitconfig.py FailClosed* — the fresh_raise step (about 7s) wasn't applied because the ledger records the traceback log text verbatim. File a follow-up: T-024 should normalise traceback bodies, or the owner should accept the change
- [low] AC1 asks for timings, ledger, coverage and mutations in the verify report; they're only in progress.md so far. Carry them into the verify report or PR body
- [info] Implementer saw test_helpers_templates.PrdCopyTest.test_copy_answers_like_a_fresh_build flake on a clock tick (T-025 scope, outside this diff)

## Review Guide

- tests/test_hooks_push.py: decide(), main_caller_only() and AGREE; confirm the patched pass of test_hook_runs_no_git runs outside main_caller_only (both callers for every row)
- tests/test_hooks_gitconfig.py: test_hook_runs_no_subprocess; same split, and file edits still go through decide_tool (both callers)
- tests/condensed/hooks.txt: the 475 caller-drop lines and the single assert line for decide()'s assertEqual
- tests/test_hooks.py: login_project() builds the module template with ProjectTest's own helpers
