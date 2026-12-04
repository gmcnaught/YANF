---
task: T-004
result: PASS
created: 2026-12-02T23:25:25Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-004/check.json
checks_passed: true
unchecked: false
---

# Verify T-004: PASS

## Summary
Round 2. QA: every acceptance criterion is proven by unit tests against the gh doubles; there is still no qa suite. The round-1 medium is fixed. _list_in_epic writes the epic's task list right after each failed link, so a run that stops later keeps it; a test covers this, including a third run that writes nothing. If that write fails, the error names the task and issue and keeps the original code. _list_in_epic makes one edit per failed link, which is bounded by the run's creates. It is idempotent: an existing epic gets one edit and the rerun writes nothing. When the epic issue is missing, parent is None and no edit is attempted. The other fixes hold: the skip warning names both labels; ports never reach --hostname or --repo, github.com:443 counts as github.com, and links keep a non-default port; labels over 50 characters fail with label-too-long before any call, with the 50-character boundary tested. Module time is 23.6s with no real sleeps. Check evidence is a fresh PASS taken after 49c7f16. Process note: round 1's adapter was written before its tests.

## Findings
- [low] plugins/yanf/lib/yanf/trackers/github.py:228-240 — When the epic's recorded issue is missing from the read, the epic is skipped and its tasks are created with no link and no task-list entry, and no warning names them. Repairing the epic later doesn't link them, because links are made only in the creating run. Fix: defer creating tasks whose epic was skipped, or warn and name each task.
- [low] plugins/yanf/lib/yanf/trackers/github.py:250-258 — Each _list_in_epic call appends another 'body' to the epic's updated entry (['body','body','body']). Deduplicate it.

## Review Guide

- github.py:199-205 + common.issue_body: the publication boundary. Titles, including task titles in the epic's task list, always leave, even with sync_bodies off. Confirm that is acceptable for public repos.
- github.py:250-258 _list_in_epic: one epic edit per failed link. On GHE without sub-issues, a large first sync makes N extra edits. It is bounded, but check it against the rate limits you expect.
- github.py:430-440 _link and the gh flags: seen only through doubles. Run one sync against a throwaway private repo (and GHE if you support it) before relying on it.
- github.py:385-397 _diff: as a mirror, sync overwrites a person's edits to issue bodies and reopens issues closed by hand. Confirm this is the intended design.
