---
task: T-052
result: PASS
created: 2026-12-08T06:36:11Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-digest/updates/T-052/check.json
checks_passed: true
unchecked: false
commit: d1a6567f456abe53a8cf8633aa7a91ecfd13d2034baede090d0c9abdd807132f
---

# Verify T-052: PASS

## Summary
QA+review: all 16 acceptance criteria proven by in-process FakeGitHub tests (61 pass, rerun) and check.json at HEAD d1a6567 (96.6s/120s, clean). Guard probed directly: all 18 TOKEN_PREFIXES, URL userinfo, ssh://git@, ?token/?access_token (any case), tokens in md links and code blocks refuse naming line only; loose patterns sent redacted; size limits exact at 60,000 chars / 120,000 bytes; empty and NUL exit 2. Only caller of tracker.comment is cli._tracker_comment, which runs outgoing_body first; failures are not logged; refusal output never holds the match. No qa suite configured.

## Findings
- [low] plugins/yanf/lib/yanf/trackers/common.py:133-141 — size is checked before loose redaction, and redaction grows text (authorization:x -> authorization:[redacted]); a 59,999-char body of such lines is sent as 93,749 chars, over GitHub's 65,536 limit, so it ends gh-failed (or E2BIG / no-cli on Linux past 128 KiB) instead of body-too-long. No leak. Fix: re-check BODY_MAX_CHARS/BYTES on the redacted text.
- [low] plugins/yanf/lib/yanf/hostcli.py:80-83 — pre-existing _AUTH_HEADER now guards a send: quoted forms ({"Authorization": "Bearer x"}, Authorization: "Bearer x") pass unredacted with no warning; ?api_key= and non-host tokens (sk-, AKIA, xoxb-) are not covered. Out of this task's scope (redact() unchanged by spec); a follow-up.
- [low] plugins/yanf/lib/yanf/trackers/github.py:576-607 — _add_comment/_upsert_marked rely on the caller having run outgoing_body; T-053 calls _upsert_marked directly. Consider checking inside the adapter, or make T-053's review confirm the digest path runs the guard.

## Review Guide

- plugins/yanf/lib/yanf/hostcli.py check_body: the strict/loose split is the public-issue boundary; decide whether quoted Authorization values and non-host tokens (sk-, AKIA, xoxb-, ?api_key=) need a follow-up before digests post unattended
- plugins/yanf/lib/yanf/trackers/github.py _upsert_marked: edits the first comment by any author carrying the marker (PRD R1); anyone who can comment can plant one, so yanf's text then appears under their name and they can re-edit it. Confirm that is acceptable for the T-053 digest
- plugins/yanf/lib/yanf/trackers/github.py comment/_upsert_marked: the guard lives in the CLI, not the adapter; T-053 must route its body through common.outgoing_body before _upsert_marked
- plugins/yanf/lib/yanf/trackers/common.py outgoing_body: limits apply before redaction; decide whether to re-check after (finding 1)
