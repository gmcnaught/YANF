---
task: T-101
result: PASS
created: 2026-12-09T13:25:35Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/learnings-tune/updates/T-101/check.json
checks_passed: true
unchecked: false
commit: bdae07532867fa5be04377e9c4a41434c290726e9054ec1d564a0ea65a446efa
---

# Verify T-101: PASS

## Summary
Every acceptance criterion is proven by tests/test_tune.py (34 tests, in-process CLI against real git repos); check.json passes at bdae075 (87 s of 120 s); scope respected; tune registered in cli.COMMANDS and components.KNOWN_SCRIPTS; cmd_tune returns a Result; no subprocess allowance entry, git goes through worktree._git. The src/** -> :(glob)**/src/** rewrite only translates a pattern into a pathspec and git still does the matching, so it is not a matcher of YANF's own. It extends the task's own 'no / -> **/ prefix' rule and rests on T-100 case 8 and the hook's globs:["src"]. Treating a multi-segment pattern as anchored is backed by case 8 (src/*.py did not match pkg/src/b.py), but src/auth/** itself was not probed. Not flagging patterns git can't take fits risk_why and is the safer direction. No qa suite in yanf.toml (readiness note, not a task failure).

## Findings
- [low] plugins/yanf/lib/yanf/rules.py:155-162 — the anchoring rule for patterns with another / (src/auth/**) and for a leading / is inferred from case 8 (src/*.py) and not probed directly. A false paths-gone needs only nested copies of the directory and Claude Code matching unanchored. Fix: add a T-100 probe case (src/auth/** vs pkg/src/auth/x.py), or for paths-gone only, skip the flag when the unanchored form (**/<pattern>) lists files
- [low] docs/cli.md (How patterns are matched) — links rules-loading.md, which exists only on T-100's branch (#172). Fix: merge T-100 first or stack T-101 on it
- [low] .yanf/epics/learnings-tune/T-101.md and the epic's interface table — still say 'a pattern with no / gets **/' and imply paths-gone for a pattern YANF can't translate. The code departs from both on purpose (progress.md). Fix: the planner updates the task and epic text to match
- [low] plugins/yanf/lib/yanf/rules.py:158-162 — anchoring is decided before brace expansion, so {a/b,c}/** anchors c/** too. This is an edge case, and the error lists fewer files, which can only lead to a false paths-gone. Fix: decide per expanded alternative

## Review Guide

- plugins/yanf/lib/yanf/rules.py:_expand: the only place YANF's reading of Claude Code patterns can diverge from Claude Code. Judge whether trailing-/** stripping plus 'another / anchors' is enough evidence, or whether paths-gone should require the unanchored form to be empty too
- plugins/yanf/lib/yanf/rules.py:397-421: any warning for a rule (unsupported pattern, budget, git refusal) suppresses both flags. This departs from the literal task text in the safe direction; confirm it is the intended contract
- docs/cli.md Stale rules: the rules-loading.md link resolves only after T-100 (#172) merges; settle the merge order
- plugins/yanf/lib/yanf/rules.py:_reports: reads verify reports with frontmatter.parse directly instead of Repo.scan, so one bad report becomes a warning, not exit 1. Check that this is acceptable alongside other readers of the same files
