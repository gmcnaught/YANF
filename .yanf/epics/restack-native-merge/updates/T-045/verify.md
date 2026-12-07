---
task: T-045
result: PASS
created: 2026-12-07T21:48:01Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/restack-native-merge/updates/T-045/check.json
checks_passed: true
unchecked: false
commit: e1c03c9539b8e51a55d12a058f160b5f2de0f70d42160d26cd78cea074a026c5
---

# Verify T-045: PASS

## Summary
QA and review: all seven criteria proven by tests in RestackMergedDependentTest plus the unchanged closed-child test; check.json ok at head e1c03c9 (98.68s of 120s). Diff stays in scope (restack.py, its test file; test file additions only). Risk medium matches the floor (below_floor false). Twelve guard-removal mutations on a scratch copy (own-PR check, base test, base test widened to walk bases, advance, return value, grandchild onto, each of the three grandchild bases, merged path disabled, closed treated as merged) each fail a test. No lost local work: _check_worktrees refuses a dirty descendant before anything changes, worktree.remove keeps a dirty worktree, and the branch is kept, so committed but unsent commits survive.

## Findings
- [low] plugins/yanf/lib/yanf/forge/restack.py:216 - if lifecycle.advance saves the task as done and then fails later (worktree removal or epic rollup raising YanfFail), the row is failed and C skipped, but a rerun of the parent no longer visits B (done) or C; recovery is restack for B, which accepts C based on main or B's branch only, not A's. Same pattern as the parent today; the task's Technical Notes accept it.
- [low] plugins/yanf/lib/yanf/forge/restack.py:187 - below a second merged dependent the third accepted base is always the top parent's branch (not the intermediate one); untested beyond the three-task fixture. Harmless in practice because the open grandchild is retargeted to onto and origin/onto is what gets merged in.
- [low] check budget - suite at 98.45s of 120s (about 18 percent headroom, up from about 93s). T-047 is docs only, so no effect there; the next task that adds restack tests should watch it.

## Review Guide

- plugins/yanf/lib/yanf/forge/restack.py:207-218: the merged-dependent path moves a second task to done from one restack call; confirm the base test (its own dependencies' branches, not the walk's bases) is the boundary you want.
- plugins/yanf/lib/yanf/forge/restack.py:185-189: grandchildren of a merged dependent go onto the parent's new base and accept three bases; the parent's branch at every depth is a design choice, not covered past three tasks.
- Routing: the PRD Verification Plan asks the harness-engineer to review the restack change; the risk scope rule has no reviewer set, so confirm that review is scheduled.
- Owner's check (2) in the scratch repository (merge the top of a two-task stack, one restack call, both done) is the only end-to-end evidence; the unit tests use a fake host.
