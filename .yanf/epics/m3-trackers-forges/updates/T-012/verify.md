---
task: T-012
result: PASS
created: 2026-12-03T01:01:12Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-012/check.json
checks_passed: true
unchecked: false
---

# Verify T-012: PASS

## Summary
Test-only speedup holds: 409 tests before and after, no skips, assertions untouched (diff limited to doubles.py, a helper in test_forge_open.py and PushTest setup). Re-ran suite: 409 OK in 43.2s. Differential run of old Python vs new sh doubles on args with spaces, quotes, newlines, unicode, empty, '!', '(', '-n', JSON stdout, stderr, exit codes, stdin, list responses, re-scripting, unscripted text and call logs gave identical results under dash and bash; 40 concurrent 20KB calls logged cleanly.

## Findings
- [low] .yanf/epics/m3-trackers-forges/updates/T-012 — the criterion asks for before/after timings per module; only the suite total (129s to 46s) is reported. Add the per-module table to the PR.
- [low] tests/doubles.py:_write_host — list-response counters (read n / echo n+1) race under concurrent calls; same as the old counts.json, and no test calls doubles concurrently.

## Review Guide

- tests/doubles.py: the generated sh double and NUL-framed log; verified identical to the old double on dash and bash here, macOS /bin/sh (bash 3.2) printf '\0' not verified.
- tests/test_hostcli.py PushTest: fixture copied per test with origin re-pointed to the copy's remote.git; only .git/config held an absolute path, and remote_refs reads self.bare, so pushes still land in a real per-test bare remote.
- tests/test_hostcli.py:325 and test_forge_drivers.py:246 assert git was NOT called; they would pass vacuously if the git double stopped logging, but positive git-call assertions in test_forge_restack/test_forge_open pass, so logging works.
