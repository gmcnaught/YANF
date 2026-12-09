---
task: T-090
result: PASS
created: 2026-12-09T13:07:14Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/watch-stage/updates/T-090/check.json
checks_passed: true
unchecked: false
commit: df7cbe9f5e641620713f2d902a2b3a4efe9617f7ce89257b8f2cf27ffde133c1
---

# Verify T-090: PASS

## Summary
All 14 acceptance criteria are met. Check evidence passes at HEAD df7cbe9 (clean), and the 61 tests in test_commit_ci, test_main_health and test_report_digest pass. Read-only gh api GETs against gmcnaught/YANF confirmed both --jq expressions on main (64-hex sha, 6 check runs). commits/<branch>/status resolves the slash branch yanf/m3-followups/T-048 to its tip sha. yanf report digest --main --json run live returns source github, ci success. The 40/64-hex sha check and the entry type validation in _entries go beyond the spec. They close the path where host text could reach a request path. Risk medium stands: no impact rule on main puts cli.py, report.py or forge/ above medium.

## Findings
- [low] plugins/yanf/lib/yanf/forge/github.py:104 — _shown turns ESC into a space but keeps the rest of an ANSI sequence ('[31m') as inert text. This meets the AC (the escape character is gone) but leaves noise. Strip CSI sequences if wanted.
- [low] plugins/yanf/lib/yanf/report.py:210 — the MAIN text line doesn't say when truncated forced ci to pending. Only the JSON carries truncated. Append '(truncated)' if a reader needs it.
- [low] docs/design.md:396,987 — still describes yanf watch, which no plan now builds. Out of this task's scope; a docs follow-up.
- [low] tests run time — yanf check used 111 s of its 120 s budget, and these modules add about 3 s. The next additions will push it over.

## Review Guide

- plugins/yanf/lib/yanf/forge/github.py commit_ci: run conclusions other than success/neutral/skipped (stale, action_required, timed_out) count as failure, reusing view_pr's _check_ci. Confirm that is the wanted reading for main's health.
- plugins/yanf/lib/yanf/report.py _main_health: auth failures and an unknown forge (bad-config) also become 'unavailable' rather than errors. The digest always exits 0 with --main. Confirm a misconfigured forge should not fail the command.
- hostcli retry: a rate-limited read retries with 2+4+8 s sleeps per call, so --main can add about 14 s or more to an optional digest section. Decide whether the PM pass should accept that.
- Verified live in this review (read-only GETs): both --jq expressions and a branch with '/'. The PR body can say so rather than listing them as unverified.
