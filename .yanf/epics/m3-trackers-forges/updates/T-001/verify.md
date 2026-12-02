---
task: T-001
result: PASS
created: 2026-12-02T22:40:21Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-001/check.json
checks_passed: true
unchecked: false
---

# Verify T-001: PASS

## Summary
QA: every criterion proven by tests/test_hostcli.py (61 pass; check PASS; test_hooks.py unchanged; diff within scope). No qa suite in [feedback] (readiness note). Review: round-2 highs fixed and verified (no tags, no push options, explicit refspec). Remaining gaps are outside the literal criteria: only the task branch is ever pushed, never forced, and nothing calls push yet. Reproduced the multi-URL case: origin with two url values gets feat on both. Rated medium, trivial fix, must land before any caller wires push.

## Findings
- [medium] plugins/yanf/lib/yanf/hostcli.py:244-250 — origin with 2+ url values and no pushurl passes the URL check and the branch lands on every URL (reproduced, git 2.43). Fix: refuse unless exactly one fetch URL and one push URL; add a PushTest.
- [low] plugins/yanf/lib/yanf/hostcli.py:239-241 — URLs are compared after run() redacts them, so URLs differing only in userinfo or token-like parts compare equal. Fix: compare raw git output, redact only the message.
- [low] plugins/yanf/lib/yanf/hostcli.py:61,74,87 — redaction misses glcbt-/glrtr-/glimt-/glagent-/glsoat- tokens, digit-free scheme-less passwords (deploy:correcthorsebattery@host), and oauth2:TOKEN@gitlab.com followed by a quote or ')' (all reproduced). Beyond the listed prefixes; extend with tests.

## Review Guide

- plugins/yanf/lib/yanf/hostcli.py _push_url_refusal: fix the multi-URL gap and raw-URL comparison before T-004/T-006/T-007/T-008 call push.
- plugins/yanf/lib/yanf/hostcli.py push(): per-key flags rather than an env scrub; pre-push hooks, receivepack, GIT_SSH_COMMAND and PATH are left to the hooks layer, so confirm that boundary is acceptable.
- plugins/yanf/lib/yanf/hostcli.py redact(): the only leak barrier for later tasks; weigh adding the newer GitLab prefixes and digit-free bare passwords against false positives on prose.
- plugins/yanf/lib/yanf/hostcli.py _classify(): substring matching on CLI wording; any non-zero auth status is treated as auth even when the cause is the network.
