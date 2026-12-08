---
task: T-049
result: PASS
created: 2026-12-08T00:20:26Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/m3-followups/updates/T-049/check.json
checks_passed: true
unchecked: false
commit: d238a840a8de0cbb6fa9890a4d81a6f2585487558a39becb257ec6379b6bf9bf
---

# Verify T-049: PASS

## Summary
All six acceptance criteria met. The two REST deny rules (hooks.py:80,82) widen the id from digits to any run without slash or whitespace; deny-only, so nothing denied before is allowed now. Nine new deny rows (tests/test_hooks.py:89-97) cover the variable, braced-variable and placeholder ids for both hosts, merge-async included, and check the merge message. Existing rows unchanged; the plain pull request read and the pr view command stay allowed (:105,:108). 73 hook tests rerun OK. check.json ok at d238a84, clean, 93.79s of 120s. Revert check taken from the progress log (9 failures against the old pattern), not rerun; static reading agrees, since digits-only cannot match those ids. Diff stays in the two scoped files; SUBPROCESS_ALLOWANCE untouched. Medium risk rating holds.

## Findings
- [low] docs/cli.md:636,640,644 and docs/design.md:651,653,665 — still describe the REST rules as matching a number in the id position; the rules now match any id without slash or whitespace. Left alone on purpose (PRD R5; docs/cli.md is in T-050's scope). Fix: a follow-up wording change to say any id.

## Review Guide

- plugins/yanf/lib/yanf/hooks.py:80,82: confirm the widened id is the only change in the two REST rules and that the GraphQL rule and the three merge-command rules are untouched; this is a guardrail file.
- Accepted false denial: any text naming the host API together with a merge endpoint path, with any word in the id position, is now denied (e.g. a commit message or docs grep). Confirm that wider false-positive surface is acceptable, as the PRD's Failure Behavior says.
- Revert evidence: the nine-failure run against the old pattern is recorded in updates/T-049/progress.md and was not rerun by the reviewer or the harness engineer.
