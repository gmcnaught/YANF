---
task: T-058
result: PASS
created: 2026-12-08T14:26:25Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-hardening/updates/T-058/check.json
checks_passed: true
unchecked: false
commit: 1d147c5fbce305c7b410232ae60258cae15962cadeda86eb77479f814b68c84b
---

# Verify T-058: PASS

## Summary
QA and review: all 15 acceptance criteria are proven by in-process FakeGitHub tests; check passes at the reviewed head (99.87s of a 120s budget); no qa suite is configured. Keyed comments and digest posts read the account first (gh api user, with --hostname off github.com), match a marker only on comments whose user.id is an int equal to that id, and count every other account's marker comment as a warning, never shown. The comment list and account reply are parsed from unredacted stdout via hostcli.run_for_parse (a distinct Unredacted type); error text on that path uses redacted stderr or the exit code, never stdout. Four of the nine redact-pattern rows break the old redacted parse, so reverting _comments to _gh fails those tests. The three harness-engineer fixes are present and tested. Departure accepted: with an empty stderr, raw-path auth/unreachable/rate-limited messages say 'exit N' instead of run's redacted-stdout fallback (stricter; identical when stderr is non-empty). Low findings only. Diff stays in scope; high risk stays correct.

## Findings
- [low] tests/test_hostcli.py:716 — RAW_NAMES leaves out hostcli._exec (hostcli.py:224), which returns the unredacted CompletedProcess; a new direct _exec caller would get raw output and the ast scan would not notice. The scan also can't see names built at run time (getattr with a concatenated string). Add _exec to RAW_NAMES with _run_raw as its only allowed caller; the run-time-name gap is acceptable.
- [low] tests/test_tracker_comment.py:491, tests/test_report_post.py:469 — the after-ours stranger has author id 11, not 9 as the criterion says. It still proves 'any other account', so no change is needed.
- [low] plugins/yanf/lib/yanf/trackers/github.py:700 — an own marker comment whose comment id isn't an int is skipped and not counted, so a fresh comment gets added. The implementer chose this and logged it; GitHub always returns int ids, so it shouldn't happen in practice.

## Review Guide

- plugins/yanf/lib/yanf/hostcli.py run_for_parse and _run_raw(reason=): the guardrail change. Confirm you accept one public way to read unredacted host output, and that the caller allowlist in tests/test_hostcli.py RawCallersTest is the control for adding another caller.
- plugins/yanf/lib/yanf/trackers/github.py _upsert_marked: only the int comment id (into the PATCH path) and a redacted html_url leave the raw parse. Check that this boundary holds and that comment bodies are used only for the first-line comparison.
- plugins/yanf/lib/yanf/trackers/github.py _account_id: a GitHub App installation token (Actions' GITHUB_TOKEN) now fails keyed comments and report post with gh-failed. Decide whether any CI workflow you run depends on that path before merging.
- Unverified against real GitHub: the gh api user reply shape and the 403 text are taken from the fake. The epic's owner check after merge is the first real run.
