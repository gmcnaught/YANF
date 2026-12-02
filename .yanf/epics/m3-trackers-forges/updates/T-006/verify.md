---
task: T-006
result: PASS
created: 2026-12-02T23:20:17Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-006/check.json
checks_passed: true
unchecked: false
---

# Verify T-006: PASS

## Summary
Round 2: every round-1 finding is fixed. forge.run hands open/restack to the action module before any host call, and tests prove a refusing action makes zero gh/glab calls. The extension list is parsed by position against an exact first-party allowlist. Auth 5xx now reports unreachable. Oversize glab descriptions are refused with body-too-large. The base.py docstring records the gh stack submit push constraint for T-007. Check PASS is fresh (after 7358526); 73 forge tests pass; test_hooks.py is unchanged; all changes are in scope.

## Findings
- [low] tests/test_forge_drivers.py — the file takes about 31s of the 50s suite. It doesn't sleep for real: time.sleep was spied in-process with 0 calls, the doubles never sleep, and the backoff runs on RecordingClock. The cost is ForgeProject setUp (about 0.4s per test, building a PRD, an epic and 3 tasks) plus spawning a Python double for each host call. Build the project once per class, or run more of the cases on DriverTest, to win back time against the 120s budget.
- [low] plugins/yanf/lib/yanf/forge/github.py:_first_party — gh extension list prints owner/repo without the host (ghrepo.FullName), so a github/gh-stack installed from another host still reads as first-party. The host test cases don't match gh's real output. This is a residual risk to note, not a blocker.

## Review Guide

- plugins/yanf/lib/yanf/forge/__init__.py run(): open and restack modules now own the 'preflight after local refusals' ordering. T-007 and T-008 must call forge.preflight(driver) themselves before their first host call.
- plugins/yanf/lib/yanf/forge/base.py docstring: the T-007 constraint around gh stack submit (push every branch through hostcli.push first, then check each remote SHA) is the push boundary. Hold T-007 to it.
- plugins/yanf/lib/yanf/forge/github.py stacking(): native detection rests on gh's extension-list format and on 'gh <unknown> --help' exiting non-zero. Both are seen only through doubles, and a gh alias named 'stack' would also read as native.
