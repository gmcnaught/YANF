---
task: T-051
result: PASS
created: 2026-12-08T02:59:41Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-digest/updates/T-051/check.json
checks_passed: true
unchecked: false
commit: fb595b69d1ad9b475e1ca9f54930d7cc4379cc958245911e470a4609bcd5f8b0
---

# Verify T-051: PASS

## Summary
All four acceptance criteria hold. AC1: test_tracker_github.py diff is the moved code plus the import block; its 44 tests pass. AC2: each case has a named test in test_fake_github.py (15 pass in 0.9s, plain TestCase, no yanf command). AC3: helpers.py and test_subprocess_guard.py untouched; the guard is active through the helpers import. AC4: check.json ok, 96.94s of 120s at HEAD fb595b6, clean. QA: no qa suite exists; behaviour is proven by the unit tests above. A probe shows the double supports what T-052/T-053 need: marker lookup by body, edit, failed edit, pin failure, 404, and 600 filler comments (serve 0.56s, six pages of 100 plus an empty seventh). The findings are low: calls off the epic's call shapes misalign silently instead of failing.

## Findings
- [low] tests/fake_github.py:50 — the echo snippet's sys.exit is swallowed because doubles._emit ignores the sh line's status, so an add with -F answers exit 0 with empty stdout and still uses up an id; the next add's reply id (7002) differs from comments(n) (7001). Fix: have the snippet print the JSON only on success and count every POST to the URL in _comment_call, or document it.
- [low] tests/fake_github.py:153 — an add without --method POST (gh api's default with -f) is answered with a success JSON but not kept in state. Fix: treat a missing --method as POST when -f is present, or answer it with a failure.
- [low] tests/fake_github.py:289 — pins() does int(a[2]) and raises ValueError for gh issue pin --repo o/r 9. It matches the epic's shape; take the first numeric argument.
- [low] tests/fake_github.py:244 — extra comments are served but not kept (known), and their ids can collide with the double's n*1000+k ids, which duplicates them in the list. Note it in the docstring.

## Review Guide

- tests/fake_github.py serve_comments/script_comment_adds: per-issue id sequences (20 by default) and the list being frozen at the last serve_comments call. Check that this fits how T-052 tests will be written, because stale reads between serves are by design.
- tests/fake_github.py:45-52: comment writes run a python -I -S snippet through /bin/sh (one extra interpreter per write), with the body passed only as argv. Look at this choice against the suite's 120s budget; earlier runs reached 147s under load.
- tests/fake_github.py:267-281 serve_digest_issues: it matches the exact argv prefix issue list --repo o/r --label yanf-digest --state X and returns only {number}. T-053 must use that order and --json number, or its reads fall through to serve's answer.
- GitHubTest.setUp still scripts gh api to answer 4242. Inside GitHubTest, a comment write or edit to an id that nothing scripted succeeds with 4242 instead of failing, so T-052's not-found and deleted-comment tests must script failures explicitly.
