---
task: T-042
result: FAIL
created: 2026-12-07T04:04:46Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/forge-open-fixes/updates/T-042/check.json
checks_passed: true
unchecked: false
commit: 734a252accdce2e58ca9c94c599cdb3ea5bf0b6d788eb247a9b7e99fd78eb8c1
---

# Verify T-042: FAIL

## Summary
11 of 12 acceptance criteria are proven by tests (156 forge open tests pass; check PASS 88.4s/120s). The base-check criterion is not met for an in-pr ancestor with no recorded pr: _check_bases skips it, though after gh stack submit that ancestor has a pull request (submit creates or updates every stack pull request, per the driver's own declaration) whose base goes unread. That state is legal and documented (yanf advance T in-pr leaves no pr; review record PASS suggests exactly that). The task's risk statement, on which the plan was approved, says every stack pull request's base is read back after submit.

## Findings
- [high] plugins/yanf/lib/yanf/forge/open.py:372-374 - an in-pr ancestor with no pr field is skipped by _check_bases, so after an exit-0 submit that ancestor's pull request (created or updated by submit) has its base unread, and the task is recorded and moved to in-pr. Fails the criterion 'gh pr view runs for each in-pr ancestor's pull request' and the description's 'every stack pull request's base is read back'. Fix: for such an ancestor, look its pull request up with _ours(drv.find_pr(<ancestor branch>)) and view it; after exit 0 none found is needs-person; or refuse with needs-person before any host write when an in-pr ancestor has no pr. Add a test that states the chosen behaviour (the test template's ancestor A has no pr, so today the skip is only implied).
- [medium] plugins/yanf/lib/yanf/forge/open.py:377-384 - the bad-pr to needs-person path in the base check has no test; a mutation that skips such an ancestor passed the suite. Add a test: ancestor pr not a pull request URL gives needs-person, no gh pr edit, pr not saved, open.json written.
- [low] tests/test_forge_open.py remote_sha_changed_by_submit - no assertion that open.json is written when submit moved a remote ref (removing the note write passed all tests). Assert the note exists.
- [low] plugins/yanf/lib/yanf/forge/open.py:257 - the pull request found after submit is not checked for state open (find_pr uses --state all). Unlikely since step 4 found none, but a check costs one line.
- [low] check takes 88.4s of the 120s budget after this change (about 80s before).
- [low] plugins/yanf/lib/yanf/forge/open.py:306 - data.note is a new key on every forge open result; docs/cli.md is left to T-043, confirm it is listed there.

## Review Guide

- plugins/yanf/lib/yanf/forge/open.py:205-209 and 281-287: a native open now overwrites the title and body of any open pull request on the task's branch, including one a person opened by hand; decide whether that is acceptable (the task asks for it).
- plugins/yanf/lib/yanf/forge/open.py:259-267: on submit exit 9, gh pr create runs with base lifecycle.stack_base(task) after the remote-ref comparison; this is a new host write on the native path, reached only after T-041's checks.
- plugins/yanf/lib/yanf/forge/open.py:364-392: the base check is the only guard against gh stack submit retargeting a pull request from a stale stack record; check that the rework covers ancestors with no recorded pr.
- gh stack submit exit codes (9 = not enabled) are from gh-stack v0.3.0 help, not observed against GitHub; the owner's scratch-repo run in the PRD verification plan is the first real evidence.
