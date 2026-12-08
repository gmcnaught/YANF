---
task: T-055
result: PASS
created: 2026-12-08T06:55:52Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-digest/updates/T-055/check.json
checks_passed: true
unchecked: false
commit: d075c8e01adba0853d1d3a6565a0416e21ada833db6bba5ea564b4455a12789f
---

# Verify T-055: PASS

## Summary
QA+review: all 7 criteria met. NOT_CREATED gains done (github.py:46); next stops offering sync for done work (lifecycle.py:438). Check evidence passes at HEAD d075c8e (98.88s/120s). test_tracker_github + test_lifecycle rerun in worktree: 69 OK. The one replaced test is the R6 reversal the task authorises; no other test changed. No qa suite configured (readiness note, not a task failure). Projection: first sync after T-057 creates 7 issues (2 epics, 5 tasks); 56 done + 2 discarded get none; no artifact has a tracker_ref yet.

## Findings
- [low] plugins/yanf/lib/yanf/trackers/github.py:235 — a task issue is linked to its epic only at creation; an open task under a done epic gets an issue with no parent and is never linked later. docs/cli.md says it gets no parent link but not that it is never fixed; add that.
- [low] plugins/yanf/lib/yanf/lifecycle.py:438 — the done/archived/discarded exclusion applies to every non-markdown tracker, but NOT_CREATED exists only in the GitHub adapter; a future adapter that creates done items would never be offered sync. Consider an adapter-level NOT_CREATED the lifecycle reads.
- [low] plugins/yanf/lib/yanf/lifecycle.py:438 — a done artifact whose issue exists only by yanf-ref label gets no yanf next offer; it is recorded and closed only when a sync runs for another reason (or by hand). Accepted by the task; worth one line in docs/cli.md.

## Review Guide

- plugins/yanf/lib/yanf/lifecycle.py:438: the only engine change outside the adapter; confirm removing done from the sync offer is acceptable for the label-only case (issue exists, no tracker_ref).
- tests/test_tracker_github.py:145: the epic's one contract change (created-then-closed reversed to not-created); confirm it matches PRD R6 and that the labelled-issue test at :165 covers the still-closed half.
- T-057 rollout: first sync on this repo creates 7 issues (m3-trackers-forges, pm-digest, T-005, T-053, T-055, T-056, T-057); statuses at switch time decide the final count.
- docs/cli.md:289: the sync bullet now carries the R6 consequences (done epic gets no issues, orphan open task gets no parent); check the wording reads as intended for users.
