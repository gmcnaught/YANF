---
task: T-115
result: PASS
created: 2026-12-10T02:58:34Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/profiles-maintenance/updates/T-115/check.json
checks_passed: true
unchecked: false
commit: 61b2c590962a187b7b8690a6b1411b37079faa62a282aaa734f4fcef5708ef2e
---

# Verify T-115: PASS

## Summary
All 8 acceptance criteria are proven by tests (spec item 3 and criterion 5 as amended 2026-12-09). yanf check passes at 61b2c59 with a clean tree. The 3 changed test modules (104 tests) pass locally, and ForgeOpenTest ran rather than skipping. The epic's contract files are unchanged; SUBPROCESS_ALLOWANCE has no new entry. The tests/test_plan_hold.py edit is setup plus the two named call sites, with no assertion changed or removed; the tests/test_task_contract_m3.py change is the one approved line. Every refusal runs before anything is written; the item is checked against its contract first (invalid), so the later promote can't fail. Fixes #N appears only when the source's host, owner and repository match origin; all other sources are a code span. No high or medium findings. No qa suite exists in [feedback].

## Findings
- [low] plugins/yanf/lib/yanf/cli.py _task_intake (exists): the message says 'discard that task first to plan it again', but the item stays promoted (schemas: promoted allows no transition), so the next --intake is refused 'gated'. test_a_discarded_task_frees_the_item resets the item to triaged by hand. Fix: drop the hint, or spec a way back for the item.
- [low] plugins/yanf/lib/yanf/validate.py:229,240: a task already in-pr whose intake was removed by hand afterwards can move to done (from the harness review). in-pr still requires intake, and moving from discarded to open still raises needs-intake.
- [low] plugins/yanf/lib/yanf/packet.py _bug: the plan packet shows the item's title, source and Description as raw Markdown. T-117 posts this packet on the issue, so @mentions and markup in a reporter's text go through. This doesn't touch the pull request body. Decide in T-117.
- [low] plugins/yanf/lib/yanf/packet.py:178: 'Intake: ref (no such intake item)' prints ref without checking its form (from the harness review). A malformed value is bad-value and can't reach in-pr.
- [low] tests/test_maintenance_task.py ForgeOpenTest: the end-to-end run uses the fixture's origin (github.invalid/example/textkit), not github.com/o/r as criterion 5 states. github.com/o/r is covered against packet.pr_body with a real origin in PullRequestLineTest.
- [low] validate doesn't check that the named item is a promoted bug (from the harness review). This isn't new: a Description can already carry Fixes #N.
- [low] yanf.toml [feedback]: no qa suite exists, so QA evidence is the unit and in-process e2e tests. This is a readiness gap, not a problem with this task.

## Review Guide

- tests/test_plan_hold.py (for T-142's builder): new helpers HoldProject.bug() and HoldProject.is_maintenance(). For the maintenance epic, HoldProject.task adds --intake with a new triaged bug. It also passes --scope tests/**, --impact low or --likelihood low for whichever the test left out, then clears them with self.edit (and clears risk if a rating was cleared). Call sites changed: MaintenanceHoldTest.test_hints_follow_the_rule (2 direct 'new task' calls gain --scope tests/** and --intake self.bug()) and MaintenanceTiersTest.test_an_impact_rule_floor_counts (2 calls gain --impact low; the impact rule floor still decides the stored risk). No assertion changed, no test removed or skipped. Also tests/test_task_contract_m3.py:47, one line: fields becomes pr url plus intake intake.
- plugins/yanf/lib/yanf/packet.py intake_line, _origin_issue, _code_span: the only line that closes an issue on merge. Confirm Fixes #N needs source to be exactly an https issue URL whose host, owner and repo all match origin. Not verified: that GitHub ignores closing keywords inside a code span.
- plugins/yanf/lib/yanf/cli.py _task_intake: an eighth refusal, invalid (exit 1), not in the task's table; it is documented in docs/cli.md and needs the owner's ruling. Also the dead end after discarding a task, in the exists message (finding above).
- plugins/yanf/lib/yanf/validate.py _intake: done and discarded tasks are exempt from needs-intake and dangling-ref (spec item 3 as amended). Every other status errors. Turning [maintenance] on for an epic that already has tasks makes validate fail for each of them.
- Criterion 5 as amended: a non-origin source now appears as 'Intake: I-001' followed by the source as a code span in parentheses, not the original literal text. The owner should confirm this amendment.
