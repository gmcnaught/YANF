---
task: T-038
result: PASS
created: 2026-12-07T01:29:11Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/forge-open-fixes/updates/T-038/check.json
checks_passed: true
unchecked: false
commit: 43f7cd346d6bdc765c2826997bb9e2b9a35135e91698e84d4452515d95dbbf64
---

# Verify T-038: PASS

## Summary
Re-verified at 43f7cd3 (check passed, 64s; forge drivers/open/restack modules: 208 tests OK). All nine acceptance criteria are met by code and tests. The rework fixes both R6 findings from the FAIL at dd89c00: the submit note now matches gh stack submit --help v0.3.0 (--auto skips the editor; --open marks new and existing stack PRs ready, including an ancestor's draft, which no ref check can see), and the init/add notes state branch creation and the checkout switch from the PRD evidence table. Tests pin these phrases and assert the old terminal claim is gone. The delta changes no argv, flag or guard.

## Findings
- [low] plugins/yanf/lib/yanf/forge/base.py:191-203 — _native(command, *extra) appends extras unchecked; only stack_init/stack_add validate theirs, and run_native takes none. No caller passes unchecked arguments, and the task specified argv[1:] + extra. T-041 must use the stack_* methods, never _native directly (the conductor is adding this to T-041's brief).
- [low, pre-existing] plugins/yanf/lib/yanf/forge/github.py:105-109 — _pr_ref echoes a rejected value unredacted; edit_pr is a new route to it.

## Review Guide

- plugins/yanf/lib/yanf/forge/github.py submit (--open): owner-approved by PRD R4/R6 and now declared accurately, but it flips existing draft PRs in the stack to ready, a host write the remote-ref check can't see. Confirm before T-041 wires submit in.
- plugins/yanf/lib/yanf/forge/base.py:191-209: one identity-matched guard now fronts five gh stack commands; extras are appended unchecked, so T-041's callers must stay on the stack_* methods.
- plugins/yanf/lib/yanf/forge/github.py:141-152: the init/add notes describe branch creation and checkout switching that R5's local-ref/worktree guard (T-041) has to catch; read them alongside T-041.
- tests/test_forge_open.py:50-56: submitted() matches by prefix so 'submit didn't run' assertions can't go vacuous; the one exact-argv pin is at :647.
