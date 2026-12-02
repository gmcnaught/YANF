---
task: T-011
result: PASS
created: 2026-12-02T23:38:59Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-011/check.json
checks_passed: true
unchecked: false
---

# Verify T-011: PASS

## Summary
QA: all five criteria are proven by tests/test_hostcli.py: 64 pass, check PASS, existing tests unchanged, diff within scope. Two fetch URLs, two pushurls and token-differing URLs are refused with no git push run and nothing on any bare remote, and the tokens stay out of the message. The comparison uses raw URLs via _run_raw; only messages are redacted. New prefixes, digit-free passwords and quote/paren cases are tested. No qa suite in [feedback] (readiness note). Review: closes the T-001 round-3 gaps; guard only narrows.

## Findings
- [low] plugins/yanf/lib/yanf/hostcli.py:63 — glffct- was added with no test; add it to test_more_gitlab_prefixes.
- [low] plugins/yanf/lib/yanf/hostcli.py:75,90 — scheme-less secrets under 8 chars (bob:short@host) and IPv6 hosts (user:secretpassword@[::1]) are still not redacted (reproduced); beyond the criteria. Fix: allow '[' in the host lookahead; weigh a lower length floor against prose false positives.

## Review Guide

- plugins/yanf/lib/yanf/hostcli.py _run_raw: the new unredacted path; check no future caller returns its output.
- plugins/yanf/lib/yanf/hostcli.py _bare: the 8-char floor now redacts prose like Note:robert.smith@example.com; acceptable bias toward hiding, but confirm.
- plugins/yanf/lib/yanf/hostcli.py _push_url_refusal: refusing any multi-URL origin is strict; confirm no supported setup relies on mirrored origins.
