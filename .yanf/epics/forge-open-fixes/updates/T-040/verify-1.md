---
task: T-040
result: FAIL
created: 2026-12-07T00:34:54Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/forge-open-fixes/updates/T-040/check.json
checks_passed: true
unchecked: false
commit: 0900e8cb87b774bea6417e21c20ebf9879840816b93f8ffe711205c10fd33387
---

# Verify T-040: FAIL

## Summary
The chained restack on GitHub with native stacking is correct and well tested: criteria 1-6 and 8 are proven by RestackNativeGitHubTest, the GitLab refusal is unchanged, and the check passed at 0900e8c. Criterion 7 ('stacking' in data on every run) is not met as written: with native stacking, restack still raises YanfFail after preflight for not-merged (restack.py:80) and an unexpected merge base (restack.py:86), and both return data null (confirmed by a probe run). No test covers those paths. Fix: return a Result carrying task, pr and stacking on those two paths, and add a native-GitHub test for each. If the owner prefers, reword the criterion to 'every run that returns data' instead.

## Findings
- [medium] plugins/yanf/lib/yanf/forge/restack.py:80,86 — criterion 7 unmet as written: after preflight has detected stacking, the not-merged and unexpected-base refusals raise YanfFail, so data is null and stacking is lost (probe: GitHub native, A open -> exit 1, not-merged, data None; A merged into 'elsewhere' -> exit 1, needs-person, data None). Return Result(data={task, pr, stacking}, errors=[...], failed=True) on both paths, or amend the criterion with the owner.
- [medium] tests/test_forge_restack.py:683 — RestackNativeGitHubTest has no test for the two post-preflight refusals with native stacking; add tests asserting exit 1, the code, data.stacking == 'native', and that nothing was pushed or merged.
- [low] docs/cli.md:337-339, docs/design.md:515,542-543, plugins/yanf/skills/run/SKILL.md:56 — these still describe restack's native refusal on GitHub; T-043 is planned to update them. Out of scope for this task, but the docs are wrong until T-043 merges.

## Review Guide

- plugins/yanf/lib/yanf/forge/restack.py:67-76: the native refusal is now limited to drivers with restack_native_chained False. Confirm that a branch rewritten by GitHub's stack tooling always reaches _catch_up's divergence check, which is the only guard against merging into a branch gh stack has rebased.
- plugins/yanf/lib/yanf/forge/github.py:102: GitHub's restack_native_chained = True turns on merges and unforced pushes in stacks that gh-stack also manages. It has not been tested against a real gh stack; the owner's M3 rerun is the evidence for that. Also consider whether gh stack's local record going stale (out of scope per the PRD) confuses a later gh stack submit.
- plugins/yanf/lib/yanf/forge/restack.py:_merge: gh stack init may turn on git rerere. The existing check refuses a merge that rerere resolved silently ('git resolved conflicts on its own'), so a stack with rerere on goes to needs-person rather than pushing; decide whether that is the behaviour you want on GitHub native stacks.
