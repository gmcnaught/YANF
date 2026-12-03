---
task: T-027
result: PASS
created: 2026-12-03T20:15:50Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-027/check.json
checks_passed: true
unchecked: false
commit: 021589f30ca3302d961a15caf7b7a15029372fedd88786d4af8e708ef64621ba
---

# Verify T-027: PASS

## Summary
Re-review after the fix (021589f). Each OpenTest arm now gets a fresh origin, and setUp asserts origin has no task branch. A GitLab-only push mutation (the push becomes --dry-run when forge is gitlab) fails OpenTest.test_opens_a_stacked_pull_request on the fixed branch and wasn't caught before the fix (0/50 at e3ba07a). Restack: each use_forge gets a new mkdtemp remote and an emptied project; a probe confirms the GitLab copy lacks the GitHub arm's restacked commit. Ledger check: 0 findings (590 tests). check.json is ok at HEAD and clean; no plugins/ or yanf.toml change. Earlier proofs (coverage 0 lost, isolation, no temp leftovers) stand.

## Findings
- [low] plugins/yanf/lib/yanf/hostcli.py:232 - dropping the ':' refspec check is an equivalent mutant: _BAD_REF also refuses ':', and no test asserts the reason text, on base or branch. File a follow-up to assert it in PushTest.refuse.
- [info] tests/test_helpers_templates.py PrdCopyTest.test_copy_answers_like_a_fresh_build flaked once on a timestamp second boundary; outside T-027 scope, worth an intake item.

## Review Guide

- tests/test_forge_open.py use_forge: the origin rmtree and the no-task-branch asserts
- tests/test_forge_drivers.py PreflightTest/StatusTest: GitLab arms keep the old twin asserts
- tests/condensed/forge.txt: mappings checked by suite_ledger
