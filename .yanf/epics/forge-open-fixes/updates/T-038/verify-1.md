---
task: T-038
result: FAIL
created: 2026-12-07T01:25:01Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/forge-open-fixes/updates/T-038/check.json
checks_passed: true
unchecked: false
commit: dd89c00b5a4e5583f062a5d4eb660ceee6f5bf3c49f935f202a32b5e2c74bf23
---

# Verify T-038: FAIL

## Summary
Code, guard and tests meet AC1-AC9 (208 tests in forge drivers/open/restack pass; check passed at dd89c00). FAIL on R6: the declaration notes, which are this task's deliverable and what forge preflight shows a person, do not say what is true. The submit note states a reason contradicted by gh-stack v0.3.0's own help and omits that --open changes existing PRs; the init/add notes omit the branch-create and checkout-switch effects recorded in the PRD's evidence table. Text-only fixes in github.py notes, the module docstring, and the pinned note strings in tests.

## Findings
- [medium] plugins/yanf/lib/yanf/forge/github.py:120-121 (and the module docstring at :22-23) — the submit note says '--auto: submit can't run without a terminal otherwise'; 'gh stack submit --help' (v0.3.0) says 'Pass --auto (or run in a non-interactive terminal) to skip the editor'. It also says only that '--auto alone creates draft pull requests', omitting that --open 'marks new and existing PRs as ready for review' (an ancestor's draft included; PRD Failure Behavior). R6 requires the note to say what is true. Fix: '--auto skips the editor so submit never waits on a terminal; --open creates new PRs ready for review and marks every existing PR in the stack ready, including one a person set to draft.' The same wrong rationale is in T-038.md's description and the PRD Problem section, so T-043's docs should not copy it.
- [medium] plugins/yanf/lib/yanf/forge/github.py:132-137 — the init/add notes say they record existing branches and 'move no branch'. Per the PRD evidence table (gh-stack v0.3.0), both create the branch if the name doesn't exist and switch the current checkout to the top branch unless it is checked out in another worktree. The notes are true for the intended case but don't mention the side effects R5's guard (T-041) exists for. Fix: state both, and that YANF compares local refs and worktree branches around each call.
- [low] plugins/yanf/lib/yanf/forge/base.py:191-203 — _native(command, *extra) appends extras unchecked; only stack_init/stack_add validate theirs with check_branch, and run_native takes none (tested by TypeError). No caller passes unchecked arguments today, and the task's notes specify argv[1:] + extra. For T-041: call the stack_* methods, never _native directly; or have _native refuse an extra starting with '-' other than the ones a method adds.
- [low, pre-existing] plugins/yanf/lib/yanf/forge/github.py:105-109 — _pr_ref echoes a rejected value unredacted; edit_pr is a new route to it. Redact as error output is redacted elsewhere.

## Review Guide

- plugins/yanf/lib/yanf/forge/github.py:116-137: the declaration notes are what forge preflight shows a person deciding whether to trust native stacking; check each sentence against gh-stack's help and the PRD evidence table.
- plugins/yanf/lib/yanf/forge/base.py:191-209: the single guard (identity match against native_names, rewrites refusal) now fronts five commands, and extras are appended unchecked; judge whether T-041 should be held to the stack_* methods.
- plugins/yanf/lib/yanf/forge/github.py submit with --open: approved by the PRD, but it flips existing draft PRs in the stack to ready, which the remote-ref check can't see. Confirm the owner still wants that before T-041 wires it in.
- tests/test_forge_open.py:50-56: submitted() matches by prefix so 'submit didn't run' assertions can't go vacuous when the argv changes; the one exact-argv pin is at :647.
