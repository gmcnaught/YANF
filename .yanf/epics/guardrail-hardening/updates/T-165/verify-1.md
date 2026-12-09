---
task: T-165
result: PASS
created: 2026-12-09T00:03:06Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/guardrail-hardening/updates/T-165/check.json
checks_passed: true
unchecked: false
commit: 9ecedb71eec5f7965cdf6d838209254d196fe40d7e2c8af6ddf948d860c1c165
---

# Verify T-165: PASS

## Summary
All ten acceptance criteria are met at 9ecedb7. The 25 tests in the two changed test files pass, and 440 refused values given to the real command line (20 of the 22 table rows, 11 characters or pairs, mid-value and at the end) all exited 2 bad-value with nothing written. The two git user.name rows are proven only by tests that mock git. The new engine validates all 330 artifacts in this repository with no issue. Two medium findings are bugs already on main, outside the criteria; they need intake items.

## Findings
- [medium] plugins/yanf/lib/yanf/artifacts.py:56 — Already on main: a value holding bytes that are not UTF-8 passes the new read-back check, then write_text empties the file before failing to encode. Observed with --why of advance to blocked: exit 1, traceback, task file 400 bytes to 0. Fix: encode the text before opening the file.
- [medium] plugins/yanf/lib/yanf/util.py:10 — Already on main: NAME_RE ends in $, which allows a trailing line feed. Observed: role new with such a slot exits 0 and leaves the project config as invalid TOML, so later commands fail with bad-config. The PRD excludes names from R1 as already checked. Fix: use fullmatch.
- [low] plugins/yanf/lib/yanf/lifecycle.py:344 — By reading, not run: if an epic file already holds a refused character, its task is saved and logged before the epic save is refused. forge/open.py:301 likewise saves after the pull request exists. No file here is affected, and validate reports such a file.
- [low] plugins/yanf/lib/yanf/util.py:15 — U+2028 and U+2029 are literal invisible characters in the source, and in both test files. Write them as escapes.
- [low] plugins/yanf/lib/yanf/util.py:85 — By reading: git output is read in text mode, which already translates line ends, so the CRLF case never runs and a carriage return ending user.name is dropped, not refused. Harmless.

## Review Guide

- Check time: 103.85 s before, 80.89 s after (implementer, one run each); the saved evidence says 81.38 s, over_budget false. Plausible: each Config.load used to start two git processes. No existing test row changed.
- plugins/yanf/lib/yanf/validate.py, _refused and _carriage_return: decide whether one CRLF line in an otherwise LF file should be an error. It also stops advance and the approval command on that file.
- plugins/yanf/lib/yanf/artifacts.py, save: every artifact write now goes through the read-back check. One-line text with quotes, commas, colons and # is accepted; a --scope with an apostrophe in one of several entries is refused, where main would merge the entries.
- Review still owed: the task asks harness-engineer to review this in verify as well. This verdict does not include that review.
- Base: the branch starts from local main db70a55; origin/main is f2c36f1 and adds T-145 (worktree.py). A trial merge has no conflicts; the tests were not run on the merged result.
