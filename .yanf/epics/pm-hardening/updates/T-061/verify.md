---
task: T-061
result: PASS
created: 2026-12-08T12:59:13Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-hardening/updates/T-061/check.json
checks_passed: true
unchecked: false
commit: ca54cf3141b0f091d515d20b75f4e55faa26d4088b8514eb6cd3276b18b84774
---

# Verify T-061: PASS

## Summary
moved_summary is added to report digest as specified: one entry per ref with first from, last to, move count and last_at, ordered by parsed last_at with ties in the order of each ref's last row; moved is unchanged and MOVED text prints one line per artifact, then unblocked lines. Every acceptance criterion maps to a test in tests/test_report_digest.py; check passed at the reviewed head (99.41s of 120s, clean tree). An end-to-end run on this repo's own log gave 157 moved rows, 48 summary entries whose moves sum to 157, entries in last_at order with exactly the six keys. The four reported departures are accepted: ordering by last-row position is what the Description's tie rule requires (the Technical Notes' stable sort of the first-seen dict would order ties by first move, and a test tells the two apart); dropping times from text lines follows the Description's line formats; null from with null to is an edge case the spec does not settle; the docs table stays within the digest section. Only low findings remain.

## Findings
- [low] plugins/yanf/lib/yanf/report.py:154-157 — a row whose from and to are both null prints '<ref>: None', and a from of empty string now prints ' → <to>' (the old code tested truthiness). Neither case comes from engine-written advance events and neither is tested; a test row pinning the chosen output for null/null would settle reported departure 3.
- [low] tests/test_report_digest.py:313 — an assertion was added inside an existing T-054 test (no-log case), beyond Description item 3's change to KEYS. It adds coverage and weakens nothing; a separate test would keep T-054's tests untouched as AC6 words it.
- [low] docs/cli.md:238 — the no-log sentence was reflowed past the file's usual line width; cosmetic.

## Review Guide

- plugins/yanf/lib/yanf/report.py _summarize: ordering uses each ref's last-row index in moved instead of the Technical Notes' stable sort by last_at. It relies on moved already being sorted by parsed time with log order kept within a tie; confirm you accept the departure, since T-062 builds on this order.
- plugins/yanf/lib/yanf/report.py _render and docs/cli.md: MOVED text lines no longer show each move's time, and the times stay only in moved under --json. Check that no reader of the text digest needs those times; the pm-pass skill reads the JSON, which T-062 changes.
- plugins/yanf/lib/yanf/report.py _moved_line: the null-from branch takes precedence over 'back to' when from and to are both null, and this is untested. Decide whether that edge case needs pinning.
