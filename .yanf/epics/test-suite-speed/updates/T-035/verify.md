---
task: T-035
result: PASS
created: 2026-12-04T03:03:30Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-035/check.json
checks_passed: true
unchecked: false
commit: cc70034aeccf30218b01381c0011ec346008f31e28dbb7c53bbe07d2832b8e4d
---

# Verify T-035: PASS

## Summary
All 3 ACs proven. Ledger check: 0 findings (647 now / 576 baseline). Dropping the version assertIn in a copy gives rule 2 + rule 3 findings. Regex leaves 3.11.4, shas, yanf-sdlc, paths, yanf_x, Yanf/YANF, rc/4-part versions alone. loads rewrite touches only arg text (e[1]); entries stay 4-tuples, set collapse can't change rule 2 (membership) or rule 3 (asserts.txt counts). Scope: only the two tests files. Unit tests 38/38; check.json ok at cc70034.

## Findings
- [low] tests/suite_ledger.py:601 _read_entry — read side runs on repr text, so a version after an escape (\n, \t, \x00: 'ok\nyanf 0.2.0') is normalised at capture but not when a pre-rule ledger is read; case params and >LONG sha256 args aren't rewritten either. Today's baseline has one version, at string start, so no effect. Fix: allow a preceding backslash escape in the lookbehind, or note the limit beside the LONG caveat.
- [low] tests/suite_ledger.py:99 YANF_VERSION — two different versions in one value collapse ('yanf 0.2.0 != yanf 0.3.0' -> same text), so a runtime-only change between them is invisible to rule 2; rule 3 still catches source edits and no test compares two yanf versions today. Worth a comment.
- [low] tests/suite_ledger.py:106 — three blank lines before class Normaliser.

## Review Guide

- tests/suite_ledger.py:601 _read_entry: rewrite applies to every ledger read, not just the old baseline; decide whether the capture/read asymmetry on escaped text needs closing before the next baseline-era rule is added this way.
- tests/suite_ledger.py:99 YANF_VERSION: unanchored to --version output, so any 'yanf X.Y.Z' in any assert arg is normalised; confirm that breadth is wanted.
