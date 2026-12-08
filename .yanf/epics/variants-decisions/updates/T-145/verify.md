---
task: T-145
result: PASS
created: 2026-12-08T22:12:11Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/variants-decisions/updates/T-145/check.json
checks_passed: true
unchecked: false
commit: 766b1b7841846aa679335f3c45079447f6306fbc3eec304f20bfe89206be0ba3
---

# Verify T-145: PASS

## Summary
All acceptance criteria proven at 766b1b7: 29 new tests pass, test_worktrees and test_forge_restack pass unchanged, check passes with no new allowance entry. The earlier medium and three lows are fixed; scratch runs with nested worktrees renamed, symlinked, unreadable or without .git lost no files.

## Findings
- [low] plugins/yanf/lib/yanf/worktree.py:223 — files edited under git's assume-unchanged flag are invisible to status, so they don't keep the worktree (seen in a scratch run at 90f413e; this check is unchanged). Git's own check misses them too; outside the criteria, no fix asked.

## Review Guide

- plugins/yanf/lib/yanf/worktree.py remove(): the order of the checks, and that each one keeps the directory rather than going on when git or the file system can't answer.
- plugins/yanf/lib/yanf/worktree.py _repository_inside(): any repository in an ignored directory keeps the worktree, so a project whose dependency tool checks out git repositories inside the tree keeps every task worktree; confirm that cost is wanted.
- forge restack (forge/restack.py:117 and 216, out of scope): it drops the reason a worktree was kept; docs/cli.md now says so. Decide whether it needs a follow-up.
