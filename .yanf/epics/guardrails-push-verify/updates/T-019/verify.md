---
task: T-019
result: PASS
created: 2026-12-03T05:06:11Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-019/check.json
checks_passed: true
unchecked: false
---

# Verify T-019: PASS

## Summary
Meets all 10 acceptance criteria and PRD R12/R16 (verify schema part). The three harness findings are fixed in 2cbdc26. 18 mutants run on test_verify_binding and test_task_contract_m3 were all killed: revision-syntax branch names (2), check.json branch mismatch, detached-HEAD acceptance, clean null or truthy (2), non-object check.json (2), is_clean_strict OSError and non-zero exit (2), lax is_clean, head==tip, dirty with --allow-unchecked, FAIL commit, the unchecked flag, rev-parse stderr meaning git, the sha shape check, and _is_sha case. Full suite: 483 tests OK in 69s (budget 120). validate is clean. check.json head equals the branch tip and clean is true. The diff stays in scope: cmd_review only in cli.py, and the m3 change is limited to the one test the owner allowed. Judgments: (1) accepting branch null (detached HEAD) is sound, because the sha plus clean:true binds the content; the branch match is an extra tightening. (2) A non-object or invalid check.json is treated as no evidence: PASS is refused with not-checked in all 5 forms tested, and --allow-unchecked records unchecked:true and checks_passed:null. Risk high, matching the rating.

## Findings
- [low] cli.py:470 — refusing a check.json branch that differs from the task's branch at the same sha is stricter than PRD R12. It is safe and can only refuse, but T-022's docs for the review record refusals should mention it.
- [low] tests/test_verify_binding.py — the non-object check.json case is tested only in a git project. The non-git path shares the parsing code and the same mutants are killed, so there is no gap today.
- [info] docs/cli.md (review record refusals, commit field) is deferred to T-022, as planned.

## Review Guide

- worktree.py valid_branch_name/branch_tip: a Python check-ref-format check runs before rev-parse; rc!=0 with stderr means git, without stderr means no-branch
- cli.py cmd_review: order is tip, dirty, not-checked (binding), not-checked (ok), exists; bound requires ok, clean is True, head==tip, and branch null or equal
- validate.py _is_sha: this repo uses SHA-256 (64 hex), which branch_tip's _SHA also accepts
