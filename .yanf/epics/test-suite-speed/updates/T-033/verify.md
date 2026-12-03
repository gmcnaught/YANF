---
task: T-033
result: PASS
created: 2026-12-03T20:14:56Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-033/check.json
checks_passed: true
unchecked: false
commit: e14909ba4743e797b01fcfc53ff8491e1e73b6ae810bf698ddf66af6e6ce8d3c
---

# Verify T-033: PASS

## Summary
Strips created/updated/approved_at from meta and path from top level; show emits no other time- or location-dependent fields. Proof script: passes 1.1s apart on the fix (fails on base), changed title still fails. check.json ok; suite_ledger 0 findings.

## Findings
None.

## Review Guide

- tests/test_helpers_templates.py:352: d['meta'] is indexed directly, so a show without meta would error loudly, which is fine
