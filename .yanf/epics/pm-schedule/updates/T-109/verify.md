---
task: T-109
result: PASS
created: 2026-12-09T14:39:35Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-schedule/updates/T-109/check.json
checks_passed: true
unchecked: false
commit: a2022d45e67c3434302ebd1ac1f150f75cacf88ed8c4d7d747f83140e34dbd64
---

# Verify T-109: PASS

## Summary
Re-verify after merging origin/main (a2022d4). report.py resolution keeps T-090's _main_health/--main and T-109's window_start/--since last-digest; cli passes digest(repo, args.since, main=args.main). Warnings order: window's, then log skip, then main_health unavailable. Task diff vs main stays within scope (8 files). test_digest_window 23, test_report_digest 25, test_main_health 15, test_fake_github 21 OK; yanf check --task T-109 passed at a2022d4, clean tree, 84s.

## Findings
- [low] plugins/yanf/lib/yanf/report.py:168 — no test covers --since last-digest together with --main (both warnings present, their order, and both host calls); add one in tests/test_digest_window.py
- [low] docs/cli.md, cli.py --since help — last-digest not mentioned; owned by T-111 per the task notes

## Review Guide

- plugins/yanf/lib/yanf/report.py: merged digest() — window_start then _main_health; confirm the warnings order (window, log, main_health) suits the digest reader
- plugins/yanf/lib/yanf/report.py module docstring: now says network calls happen with --since last-digest or --main; check it reads right
- plugins/yanf/lib/yanf/trackers/github.py last_digest: only a parsed time leaves the comment reads; other people's comment text must not reach the result or log
