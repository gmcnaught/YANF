---
task: T-054
result: PASS
created: 2026-12-08T02:59:13Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-digest/updates/T-054/check.json
checks_passed: true
unchecked: false
commit: 4714df98f0a38446bef51da0ea401adc097002ff5d8f97481c6e7f8a9ce215d5
---

# Verify T-054: PASS

## Summary
All 12 acceptance criteria are met. The 19 in-process tests in test_report_digest pass (1.4s), and the recorded check passed in 96.43s, inside the 120s budget. A read-only run against the real project matches .yanf/log.jsonl: in a fixed window the 85 rows equal the 82 advance events plus 3 PRD gate-approve events. The window holds three PRD approvals (restack-native-merge, m3-followups, pm-digest), all as in-review to approved. The two task plan approvals (T-043, T-044) are left out, and T-048, T-049 and T-050 show in-pr to done. Bad --since and report post both exit 2. log.read is unchanged. The command returns a Result and prints nothing. report is registered in COMMANDS and KNOWN_SCRIPTS. The diff stays within scope. The project has no qa suite.

## Findings
- [low] plugins/yanf/lib/yanf/report.py:96 — an archived epic is listed in every digest, at any window, because only status done is filtered out. This follows the literal R3 wording. Excluding archived (or archived before since) would keep the EPICS section short.
- [low] plugins/yanf/lib/yanf/report.py:156 / cli.py:657 — the post stub's parameter is named body, but cmd_report passes args.body_file (a path). T-053 should settle whether post takes the path or the text.
- [low] plugins/yanf/lib/yanf/report.py:113 — since is printed with strftime, which drops fractional seconds from an ISO --since. The window compares the exact value, so the printed since can be up to 1s earlier than the real start.

## Review Guide

- plugins/yanf/lib/yanf/report.py:66-69: moved treats only prd/ gate-approve events as moves, as the reworded criterion says. Confirm that matches how the T-056 pm-pass skill will describe approvals.
- plugins/yanf/lib/yanf/report.py:80-89: done_since and unblocked count a task only if it moved to done in the window and is still done. A task reopened later drops out. Check this is the reading you want.
- tests/test_report_digest.py:230-247: the subprocess criterion is checked relative to Config.load (two git rev-parse calls per command). The digest adds none; this rests on the reworded criterion, not on zero subprocesses.
- plugins/yanf/lib/yanf/cli.py:649-657 + report.py:156: the post skeleton (flag cross-rejection, stub signature) is what T-053 builds on; check it fits T-053's plan.
