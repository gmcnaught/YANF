---
task: T-109
result: PASS
created: 2026-12-09T13:59:13Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-schedule/updates/T-109/check.json
checks_passed: true
unchecked: false
commit: 72ccf1d5f48ac8028bf8b4861272cb8cda5bcedbbdba2d5c5552d36783c2096c
---

# Verify T-109: PASS

## Summary
All 11 acceptance criteria are proven by tests/test_digest_window.py against FakeGitHub, plus markdown cases. last_digest reuses _account_id, _digest_issues and _comments unchanged, so RAW_CALLS stays and test_hostcli passes. A newer marker comment from another account, an impossible date, a bool or string author id, and a bad or missing updated_at are each skipped. An edit to an older date's digest does not move the start. An account_id mismatch exits 2 config; in text mode it prints the message (probed). auth, rate-limited, unreachable and too-many-comments exit 1 and print no digest. Other --since forms make no gh call. The check passed in 81.9s of the 120s budget. QA: there is no qa suite; behavior is covered only by the in-process double.

## Findings
- [low] plugins/yanf/lib/yanf/trackers/github.py:736,793 — the reused _account_id/_comments errors end 'nothing was posted', which misdescribes a read-only digest run; a caller-supplied verb would fix it (outside this task's no-change reuse)
- [low] plugins/yanf/lib/yanf/trackers/github.py:168 — _utc_time accepts a date-only updated_at as midnight UTC; GitHub never sends one, so harmless

## Review Guide

- plugins/yanf/lib/yanf/trackers/github.py last_digest: the newest comment is chosen by its marker date, not by updated_at, and two of ours with the same date resolve to the first listed. Check that this matches what post_digest edits.
- plugins/yanf/lib/yanf/report.py window_start: last-digest is the only --since form that loads the tracker and calls the network. A clamped start keeps since_source last-digest and adds one warning line that carries the parsed time.
- Scheduled run: the account comes from [tracker] account_id through T-108's installation-token path. That path is tested in T-108, not here against last_digest.
- There is no qa suite. Nothing runs against real GitHub, so updated_at parsing has been checked only against strings the double serves.
