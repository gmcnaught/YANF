---
task: T-078
result: PASS
created: 2026-12-09T19:01:55Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/extend-role-overlays/updates/T-078/check.json
checks_passed: true
unchecked: false
commit: 922535f9164a99c6b0a68d9f31f005e62e4a27703f3ce3c585d1bb397d2fccc4
---

# Verify T-078: PASS

## Summary
All 14 acceptance criteria are met. Each is covered by tests/test_extend_steps.py (36 tests, re-run green at 922535f), and most of those tests drive yanf next --json in-process against a git project. yanf check passed at 922535f (85 s, clean tree). No changes to transitions, gates, hooks, risk.py or the subprocess allowance; the step list is advisory until T-079. When git can't say what changed or the rules can't be read, the steps are included. Risk rating high is correct; no higher rating is warranted.

## Findings
- [low] [fail-open] plugins/yanf/lib/yanf/lifecycle.py:487 — a rule with a reviewer is dropped with no error step when [risk] is not a table (:472), when min is missing or not a risk level, or when paths is missing, empty or a string, because risk.impact_rules:55 filters those rules out. Fix: report them as impact-rule error steps and include the reviewer. Follow-up; T-176 covers [risk] not a table
- [low] [tests] tests/test_extend_steps.py:323 — the unreadable-rules cases cover neither [risk] that is not a table nor a rule with an invalid min
- [low] [cost] plugins/yanf/lib/yanf/lifecycle.py:433 — when a reviewer rule or a when entry exists, yanf next and yanf status run two git commands for each task that has stage steps. This repo measured about 80 ms; the cost grows with the number of tasks in verify
- [low] [clarity] plugins/yanf/lib/yanf/lifecycle.py:485 — with unreadable rules, a rule without why whose paths is not a list gets why as an empty string
- [low] [readiness] yanf.toml:84 — there is no qa suite, so the criteria are proven only by unit tests that drive yanf next in-process

## Review Guide

- plugins/yanf/lib/yanf/lifecycle.py:438-503: matching (scope OR diff for rules; diff, or scope when there is no branch, for entries) decides which specialist reviews a change gets; check that this asymmetry is intended
- plugins/yanf/lib/yanf/lifecycle.py:465-487: which malformed rules become error steps and which are silently dropped; the dropped cases are the fail-open gap
- plugins/yanf/lib/yanf/lifecycle.py:526-532: _task_action now runs git inside yanf next and yanf status; judge the per-task cost against how often the conductor calls next
- T-079 dependency: the list is advisory until T-079 gates on it, so the fail-open gap only starts to matter for enforcement once T-079 lands
