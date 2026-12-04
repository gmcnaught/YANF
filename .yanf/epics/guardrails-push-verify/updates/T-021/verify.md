---
task: T-021
result: PASS
created: 2026-12-03T15:44:07Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-021/check.json
checks_passed: true
unchecked: false
commit: 7a0d9d520b9c28ee98870ab7a79bc20beae3dd30ed2ad1c3a3eb20dc5f2918a1
---

# Verify T-021: PASS

## Summary
forge open pushes <V>:refs/heads/<b> without -u; native check compares with V; each ancestor is checked (L=V push V, L=O skip, else needs-person naming A/L/V/O) read-only before any push; host codes keep auth/unreachable/rate-limited naming the ancestor. hostcli.push(sha=) refuses non 40/64-lowercase-hex values without git; no-sha path and restack unchanged. All 11 ACs mapped to tests; race test shows origin at V, pr recorded, task in-verify, advance refuses not-verified. 29 of 31 mutants killed (incl. all four fixes); 2 survivors noted below. Suite 80.5s of 120s (forge_open +3s).

## Findings
- [low] plugins/yanf/lib/yanf/forge/open.py:120 — the 'sha is None -> not-verified' guard is untested (mutant removing it survives); if it regressed, push(sha=None) would fall back to pushing the branch tip with -u. Add a test that patches verified_commit to None after step 3.
- [low] tests/test_forge_open.py — native tests use a one-ancestor stack, so 'every ancestor checked before any push' and 'A and the ancestors after it aren't pushed' (R15) are unproven for depth >1. Add a three-task native stack test.

## Review Guide

- forge/open.py _check_ancestors/_send_ancestors: L=V pushes V without checking O is an ancestor of V; a diverged origin is caught only by git's non-fast-forward refusal at send time, after the task's own push. Confirm that ordering is acceptable.
- forge/open.py step 8: in the race, pr is saved while the task stays in-verify with origin at V; confirm the recovery path (re-verify, then forge open finds the PR) is what the owner wants.
- hostcli.py sha_refusal: lowercase-only hex accepted; this repo is sha-256 (64 hex), which is covered by the shape test but not by an end-to-end push.
