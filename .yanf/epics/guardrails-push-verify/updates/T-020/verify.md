---
task: T-020
result: PASS
created: 2026-12-03T14:42:04Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-020/check.json
checks_passed: true
unchecked: false
commit: 97db8d19817fadfbac30b0d6b430f803429ed2969a4c2f2f6d48e9edc8b813b6
---

# Verify T-020: PASS

## Summary
Round 2: the origin rule now matches amended R13 exactly: absent, equal to V, or an ancestor of V by local 'git merge-base --is-ancestor'; diverged, descendant and not-present shas refuse not-verified. Mutation run: 17 of 20 killed; survivors are one equivalent (dropping the equality shortcut) and two untested refusal-code paths that still refuse. Probes in a scratch copy confirm that a descendant present locally refuses, that 128 with the commit present is git, and that V1->V2->V3 re-entry works. Round-1 fixes hold: get-url, duplicate ref, origin cwd, open.py reorder (test_dirty kills the revert), done/in-pr legacy. All 7 ACs met; check passes at 97db8d1, clean, 69s/120s.

## Findings
- [low] plugins/yanf/lib/yanf/lifecycle.py:195-210 — the judgement call stands: exit 128 with the commit present is a git failure, not an unknown object, so 'git' is right and still refuses. But that branch is untested (dropping the cat-file probe survives), and so is git becoming unavailable during merge-base (-> None survives). Add a scripted-128 test.
- [low] plugins/yanf/lib/yanf/forge/open.py:13-17 and tests/test_inpr_binding.py:1-7 — the docstrings still say origin is 'absent or at that commit'; add 'or an ancestor of it'. _is_ancestor's docstring says a missing object returns False; it returns None.
- [low] carried from round 1: docs/cli.md still doesn't note that forge open now refuses an in-pr task without a pr whose report predates commit binding.

## Review Guide

- lifecycle.py _is_ancestor/_check_verified_commit: the amended origin rule; confirm 'ancestor' means only O is-ancestor-of V, never the reverse
- forge/open.py:71-83: the dirty check runs before _preconditions, so ls-remote is the first host call
