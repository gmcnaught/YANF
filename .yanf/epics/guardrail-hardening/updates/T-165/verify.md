---
task: T-165
result: PASS
created: 2026-12-09T00:15:49Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/guardrail-hardening/updates/T-165/check.json
checks_passed: true
unchecked: false
commit: 68a9d0d2a38de4494e72c6d9d87737e06e7f23c99ff3bfa18c7fe5ccc8438a51
---

# Verify T-165: PASS

## Summary
All ten acceptance criteria are met at 68a9d0d, and the three findings from the first round are fixed. The 31 tests in the two changed files pass; 17 of them fail on the code before T-165. Through the real command line: 440 refused values exited 2 bad-value with nothing written, 12 names ending in a line break exited 2 bad-name, and text that is not UTF-8 emptied no file. The two git user.name rows are proven only by tests that mock git. The new engine validates all 331 artifacts in this repository. The harness-engineer step ran first and reports nothing blocking; the findings below are for intake, except the docs one, which is T-170.

## Findings
- [medium] plugins/yanf/lib/yanf/roles.py:69 — Intake, predates T-165 (harness-engineer; confirmed by reading): role new finds the roles table only when its header starts the line in the plain form. An indented, spaced, inline or dotted form gets a second table, so the project config stops loading. It needs a config a person wrote that way.
- [low] plugins/yanf/lib/yanf/trackers/markdown.py:52 — Intake (harness-engineer, inferred, not run): report post with a non-UTF-8 byte on standard input may empty that day report, since the file is opened before the text is encoded.
- [low] plugins/yanf/lib/yanf/lifecycle.py:344 — Intake (by reading): if an epic file already holds a refused character, its task is saved and logged before the epic save is refused.
- [low] plugins/yanf/lib/yanf/util.py:85 — Intake (by reading): a carriage return ending git user.name is dropped, not refused. Harmless.
- [low] docs/cli.md — T-170: no mention of bad-value or of full option names.

## Review Guide

- Decide first, plugins/yanf/lib/yanf/validate.py, _refused and _carriage_return: should one CRLF line in the frontmatter of an otherwise LF file be an error? It is now, and it also stops advance and the approval command on that file. A file that is CRLF throughout is fine. No file here is affected.
- plugins/yanf/lib/yanf/artifacts.py, save: every artifact write now passes the read-back and encoding checks, from merge on. One-line text with quotes, commas, colons and # is accepted; a --scope list with an apostrophe in an entry can be refused.
- plugins/yanf/lib/yanf/cli.py, the checks at the top of each command: compare them with the table in R1 of the PRD. The advance --why check applies only when moving to blocked.
- Check time: 103.85 s before, 82.39 s after, over_budget false. No existing test row changed.
