---
task: T-008
result: FAIL
created: 2026-12-03T00:09:48Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-008/check.json
checks_passed: true
unchecked: false
---

# Verify T-008: FAIL

## Summary
QA: 30 tests cover every acceptance criterion and none fails. The check is a fresh PASS, test_hooks.py is unchanged, and the diff stays in scope. Review: the core design is sound. The only push is hostcli.push, never forced; merges happen only in the task's own worktree, and the abort is verified; the new base is bounded; closed, merged, wrong-base and diverged children all fail closed. FAIL on a high, reproduced end to end through yanf forge restack. Git config branch.<b>.mergeOptions changes the restack merge. With --no-commit it exits 0, reports B restacked and retargeted to main without main merged, and leaves B's worktree mid-merge. With -s ours it pushes a merge that drops the base's changes. The harness engineer's mediums on local-only merge content and the missing-head check hold. The _merge to _integrate rename is an owner decision and doesn't block.

## Findings
- [high] plugins/yanf/lib/yanf/forge/restack.py:340 (also 324) — git merge reads branch.<b>.mergeOptions from config. --no-commit or --squash exits 0 with HEAD unmoved, sets merged, retargets and reports restacked. -s ours or -X ours pushes a merge without the base's changes. Fix: run both merges as git -c branch.<b>.mergeOptions= (as hostcli.push already does with push.pushOption=). After the merge, require HEAD's parents to be [before, onto], no MERGE_HEAD and a clean tree. Require HEAD's tree to equal git merge-tree --write-tree before onto, since a parents check alone passes -s ours. Add a test with each option set.
- [medium] plugins/yanf/lib/yanf/forge/restack.py:327 — rev-list --no-merges lets any local-only merge commit through, whatever it contains, and it is then pushed to another task's branch. Fix, keeping the person-resolves acceptance criterion: accept a local-only merge only when its second parent is reachable from origin/<onto> and either its tree equals merge-tree --write-tree of its parents, or that merge conflicts and the task has restack.json (the person's resolution). Anything else is needs-person. Add a test with an extra edit inside a merge commit.
- [medium] plugins/yanf/lib/yanf/forge/restack.py:74,168 — The head-branch check is skipped when the host returns no head, so a parent can be moved to done without proof that the PR is its own. Fail closed: a missing head is needs-person. Same-repository (fork) checks need a driver field; send that to T-006 as a follow-up.
- [low] plugins/yanf/lib/yanf/forge/restack.py:336 — _merge was renamed _integrate (c90e14d) to pass test_forge_drivers.py:495's merge/push name ban. It adds no capability (that test's argv check already leaves restack.py out), but it hides intent from a guard. Owner decision: approve the real name plus an explicit restack.py allowlist entry (outside T-008's scope, so it needs a scope extension), or keep the name and say in its docstring that it is a local git merge. Doesn't block.
- [low] tests/test_forge_restack.py — The suite takes 111s against a 120s budget, 31s of it this module; it's git-subprocess-bound, with no real sleeps. The next task will exceed the budget.

## Review Guide

- restack.py:336-352 _integrate and :312-333 _catch_up: the integrity boundary for pushes to other tasks' branches. Check that the fix pins git config and verifies the result, not just the exit code.
- Permission reach (Technical Notes): after merge, any agent allowed Bash(yanf *) can push merge commits to other tasks' branches without a prompt. A person should accept that explicitly.
- restack.py:70-92: the parent is moved to done based on the host's word. Check the pr-to-branch binding and the fork follow-up to T-006.
- tests/test_forge_drivers.py:495: owner decision on the naming guard (allowlist restack.py or keep _integrate).
