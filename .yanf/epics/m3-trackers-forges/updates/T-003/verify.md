---
task: T-003
result: PASS
created: 2026-12-02T22:49:59Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-003/check.json
checks_passed: true
unchecked: false
---

# Verify T-003: PASS

## Summary
All 9 acceptance criteria met with tests (193 pass; check.json fresh PASS at 17d77c5). QA: no qa suite configured (readiness note); CLI smoke confirmed string and table forms, init --tracker github, jira/github -> not-implemented exit 2, markdown sync empty, record no-tracker/unknown-ref, token warning names key only. ModuleNotFoundError check compares e.name to the adapter's full module name, so a missing dependency inside an adapter is re-raised, not masked (tested). jira->jira-rest test change is sanctioned by the epic contract; jira still yields not-implemented today. Jira default map matches the brief. Risk medium is right: no guardrail files touched.

## Findings
- [low] plugins/yanf/lib/yanf/config.py:82 — _drop_credentials recurses into tables but not arrays of tables, so [[tracker.x]] token = ... reaches tracker_settings (verified); also recurse into lists of dicts.
- [low] plugins/yanf/lib/yanf/config.py:22 — CREDENTIAL_KEY misses common names such as auth, pat, pwd, bearer (auth = ... passes through unwarned); widen the pattern.
- [low] plugins/yanf/lib/yanf/trackers/__init__.py:38 — the re-raised ModuleNotFoundError escapes cmd_tracker as a traceback with exit 1, which the CLI contract reserves for expected failures; wrap it as YanfError (exit 2) naming the missing module.

## Review Guide

- trackers/common.py DEFAULT_STATUS_MAPS: 'In Review' is not in Jira's default company-managed workflow, and discarded->Done loses the Won't Do resolution; confirm these defaults before T-005 emits transitions.
- config.py tracker_settings: the only barrier between yanf.toml and adapters; T-004/T-005 must read settings only through it and never serialize the whole table into operations or logs.
- cli.py cmd_tracker: data shape of tracker sync grew from {tracker, created} to six keys; additive, but check any skill prose that parses it.
