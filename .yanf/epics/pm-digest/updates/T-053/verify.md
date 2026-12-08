---
task: T-053
result: PASS
created: 2026-12-08T06:49:21Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-digest/updates/T-053/check.json
checks_passed: true
unchecked: false
commit: 6d2ecdc5a23822bd8806455c453fd548baeb2579be6e9e7c2785b479374d62d5
---

# Verify T-053: PASS

## Summary
QA+review. Diff vs main (main...HEAD shows only T-053; T-052 merged). All 14 acceptance criteria proven by tests/test_report_post.py through FakeGitHub plus a scratch markdown run (file written, untracked, no commit, token refused exit 1 and absent from output and log, bad date exit 2). report.post runs outgoing_body before get_tracker/remote on both trackers. Fresh yanf check passes 98.4s/120s at 6d2ecdc. Deviations accepted: stub test replaced (file now in scope; old assertion held only until this task), issue_created/warnings are additive, fake_github fixes are test-only. No high or medium findings.

## Findings
- [low] plugins/yanf/lib/yanf/trackers/github.py:671 - a pin that hostcli refuses as auth/rate-limited/unreachable is swallowed. Acceptable: the issue already exists and a real credential failure surfaces on the next call (comment read), but a rate-limited pin costs ~14s of retries before continuing; the pin is never retried on later runs, only warned once.
- [low] plugins/yanf/lib/yanf/trackers/github.py:651 - --limit 100 on the open digest-issue list: with more than 100 open yanf-digest issues the lowest number can be missed (gh lists newest first). Unlikely; noted in progress.md.
- [low] plugins/yanf/lib/yanf/trackers/github.py:612 - inherited from T-052: the date marker matches a comment by any author. On a public repo a stranger can post a comment starting with a future date's marker; the PATCH then fails 403 (gh-failed, no digest that day) or, for an admin login, overwrites the stranger's comment. Filtering by the authenticated login would close it; PRD Failure Behavior 'Abuse' claims others' text is never read.

## Review Guide

- plugins/yanf/lib/yanf/trackers/github.py _create_digest_issue: decide whether swallowing hostcli's auth/rate-limited refusal on gh issue pin is right; the comment then proceeds and fails on its own if credentials are really bad.
- plugins/yanf/lib/yanf/trackers/github.py _upsert_marked (shared with tracker comment): marker match by any author on a public digest issue; decide whether to restrict to the gh login before T-056 schedules posts.
- tests/test_report_digest.py: out-of-original-scope change (commit 6d2ecdc) replacing T-054's not-implemented stub with test_post_needs_a_body_file; conductor added the file to scope, confirm.
- Not verified here: a real GitHub pin/label/issue create (all calls are FakeGitHub); the owner's check on gmcnaught/YANF after R8 covers it.
