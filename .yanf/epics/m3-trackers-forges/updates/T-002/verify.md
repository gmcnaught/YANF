---
task: T-002
result: PASS
created: 2026-12-02T22:31:15Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-002/check.json
checks_passed: true
unchecked: false
---

# Verify T-002: PASS

## Summary
Round 2. All six criteria proven by in-process end-to-end tests (validate, advance in-verify to in-pr to done keeping pr); 89 tests pass, check PASS (ran 22:29:48, after d396daa). The round-1 lows are fixed and pinned by tests: host required, whitespace and control characters rejected, pr: [] passes, unknown field type reports unknown-type instead of raising. Diff stays in scope (schemas.py, validate.py, new test file); GATED, statuses, transitions, required fields, DEP_SATISFIED and test_hooks.py are unchanged; nothing is loosened. No qa suite is configured; the CLI-level tests stand in. Risk high is right; nothing justifies higher.

## Findings
- [low] plugins/yanf/lib/yanf/validate.py:82 — bad ports pass (https://a.test:x/, https://a.test:99999/, https://a.test:-1/) because parts.port is never read; https://a.test%00/ also passes with a percent-encoded host. Read parts.port inside the existing try (it raises ValueError) and add these to the bad list in the test.
- [low] plugins/yanf/lib/yanf/validate.py:40 — carried from round 1: a malformed pr (or unknown-type) blocks every yanf advance for the task, including blocked and discarded, since lifecycle.py validates after any transition. Same as a bad enum today; T-007 should write only URLs that pass _is_url.
- [low] tests/test_task_contract_m3.py:65 — carried from round 1: criterion 5 says the URL is quoted on write, but frontmatter writes it bare; it round-trips equal. Reword the criterion rather than touch frontmatter.py.

## Review Guide

- plugins/yanf/lib/yanf/validate.py fields loop: it runs inside every yanf advance. Decide whether a bad optional typed field should block discard and blocked moves, or warn on those.
- plugins/yanf/lib/yanf/validate.py _is_url: how strict the URL check should be (ports, percent-encoded hosts); T-007 forge open is the writer, so align the two.
- plugins/yanf/lib/yanf/schemas.py fields map and the new unknown-type issue code: this is the extension point for future typed fields; confirm its shape and fail-closed behaviour are the contract you want.
