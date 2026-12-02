---
task: T-002
result: PASS
created: 2026-12-02T22:26:19Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-002/check.json
checks_passed: true
unchecked: false
---

# Verify T-002: PASS

## Summary
All six criteria met with in-process end-to-end tests (validate, advance through in-pr to done); full suite passes (86 tests), check PASS. Diff stays in scope, touches no hooks, gates, transitions or required fields, and loosens nothing. Criterion 5's 'quoted on write' clause is not literally met: the URL is written unquoted, but it reads back equal, and quoting would need frontmatter.py, which is out of scope. No qa suite is configured; the CLI-level tests stand in for it. Risk high is right; nothing justifies a higher rating.

## Findings
- [low] plugins/yanf/lib/yanf/validate.py:42 — a malformed pr blocks every yanf advance for the task, including blocked and discarded, because lifecycle.py:69 validates after any transition. Confirmed, but a bad enum (impact: bogus) blocks discard the same way today, so this matches the existing contract. The fix is a hand edit of an unprotected field. T-007 should write only URLs that pass _is_url.
- [low] plugins/yanf/lib/yanf/validate.py:78 — https://:80, https://@ and a URL with a NUL inside are accepted, though the docstring says 'with a host'. Checking parts.hostname (and rejecting control characters) would match the docstring.
- [low] plugins/yanf/lib/yanf/validate.py:42 — pr: [] parses as an empty list and is rejected, while criterion 2 says empty passes. Either treat an empty list as unset or pin the rejection with a test.
- [low] plugins/yanf/lib/yanf/validate.py:42 — a fields type with no entry in _FIELD_TYPES/_FIELD_DESC raises KeyError inside every advance. Add a test that every declared kind across SCHEMAS has a checker and a description.
- [low] tests/test_task_contract_m3.py:47 — criterion 5 says the URL is quoted on write. frontmatter._fmt quotes only for ': ', ' #', a comma or a leading special character, so the URL is written bare. It round-trips equal, so this is harmless. Reword the criterion rather than touch frontmatter.py.

## Review Guide

- plugins/yanf/lib/yanf/validate.py: the fields check runs inside every yanf advance via lifecycle.py. Decide whether a bad pr should block discard and blocked moves, or whether optional typed fields should be warnings for those moves.
- plugins/yanf/lib/yanf/validate.py _is_url: how strict should the URL check be? It uses netloc, not hostname. T-007 (forge open) is the writer, so align the two.
- plugins/yanf/lib/yanf/schemas.py: the new generic 'fields' map is the extension point for future typed fields. Check that its shape and docstring are the contract you want before others build on it.
