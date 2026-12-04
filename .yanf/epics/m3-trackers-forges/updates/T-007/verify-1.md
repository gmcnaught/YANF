---
task: T-007
result: FAIL
created: 2026-12-03T00:02:09Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-007/check.json
checks_passed: true
unchecked: false
---

# Verify T-007: FAIL

## Summary
The chained flow, the refusal order (nothing reaches the host or pushes before not-verified, risk-raised, gated or dirty), the pr URL check, body fitting and reruns all hold. The suite passes and check evidence is fresh. But the native path lets gh stack submit push stack branches outside hostcli.push. It only detects a change after the fact, and not at all when submit exits non-zero, which breaks the PRD's 'no force pushes, ever' and T-006's recorded constraint. A merged or fork pull request can also be recorded as the task's PR.

## Findings
- [high] plugins/yanf/lib/yanf/forge/open.py:101-104 — only the task branch goes through hostcli.push; gh stack submit can then push (or force-push) parent stack branches without the guard, unseen by hooks. If run_native exits non-zero after a partial push, _ok raises and _check_remote_unchanged never runs. The check covers only heads on origin, and only detects a push after it happens. Fix (option a, which keeps the PRD/T-007 native submit the owner chose): before submit, push every ancestor task branch on the stack_base chain through hostcli.push and return needs-person, without submitting, if any push is refused or non-fast-forward. Snapshot heads and tags on every remote, run run_native in try/finally, compare in the finally, and return needs-person naming any moved ref even when submit failed. Add tests for an ancestor with unpushed commits, an ancestor that diverged, and submit failing after moving a ref.
- [medium] plugins/yanf/lib/yanf/forge/open.py:78 — only a closed PR is refused. A merged PR is reused: the branch is pushed again and the task moves to in-pr against a dead PR, so commits made after the merge are never reviewed. Fix: refuse merged the same way (needs-person), with a test.
- [medium] plugins/yanf/lib/yanf/forge/github.py:find_pr (used at open.py:77) — gh pr list --head matches by branch name only, so a fork's PR with the same branch name can be recorded as the task's PR. On a public repo an outsider can arrange that. Fix: request isCrossRepository/headRepositoryOwner (GitLab: source_project_id == target_project_id) and ignore cross-repository PRs, with tests. This is a driver gap: extend T-007's scope to the driver files, or land a T-006 follow-up first.
- [medium] plugins/yanf/lib/yanf/lifecycle.py:136 (pre-existing, out of scope) — a PASS verify report isn't tied to a commit, so commits made after verify are pushed as verified. forge open now makes this live. It needs its own task with harness-engineer review (lifecycle.py is a guardrail file); it doesn't block this one.
- [low] tests/test_forge_open.py — the 28 tests each rebuild a project, a bare remote and worktrees. The suite is now 93s of a 120s budget, and T-008's tests will push it over. Share fixtures per class (setUpClass, then copy the repo) or move pure cases like fit() off ProjectTest.

## Review Guide

- forge/open.py native branch: the push boundary. Check that after the fix no ref can move on any remote without hostcli.push having pushed it first, including when submit fails.
- forge/github.py find_pr / open.py reuse: which existing PRs may be adopted as the task's (state, same repository, base). Adoption is a trust decision.
- lifecycle.py verify report vs the pushed commit: decide whether forge open should refuse when the branch moved after verify. That needs a guardrail task.
