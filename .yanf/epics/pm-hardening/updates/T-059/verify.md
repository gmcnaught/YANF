---
task: T-059
result: PASS
created: 2026-12-08T15:18:30Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-hardening/updates/T-059/check.json
checks_passed: true
unchecked: false
commit: 184a771b1b37e11d6f67b8bbba50ce6bf261abea0ab3803b0f3c748e6f9d0b39
---

# Verify T-059: PASS

## Summary
QA then review. The check passes at head 184a771. Every acceptance criterion except the time budget is shown by a test or by running the code: refused rows for each new format on both commands (JSON output, text output, audit log, no host call), the must-pass phrases sent unchanged by both commands, a quoted header redacted with a warning, the six redact criteria (a PEM block through its END line; BEGIN and END in two comments of a JSON list not joined; the two query values fully replaced; compact JSON lists left valid), a stranger's comment with a secret query parameter still giving updated, and the size check after redaction on both commands. Existing tests in test_hostcli.py and test_outgoing_body.py have no removed or changed lines. No subprocess allowance entry was added; the largest new test method starts 52 subprocesses (limit 100). The harness-engineer's fixes are in place: a separate refusal pattern for query parameters, with a test that refusal is never narrower than redaction; quoted query values redacted; the rewritten header pattern; escape pairs taken whole in an unquoted header value; keys found after a JSON escape; PGP blocks; PEM keys with no END line. Design section 7 matches the code. The time budget is at risk but not failed by this change: the three task modules add about 5 seconds of serial time and 200 subprocesses, and the two recorded check runs at head (114 and 123 seconds) were taken under heavy unrelated load.

## Findings
- [medium] .yanf/epics/pm-hardening/updates/T-059/check.json:7 — the recorded check at head is over its 120-second budget (122.8 s; the implementer's run at the same head took 114.4 s), so the criterion 'yanf check passes within 120 seconds' is not proven at head. Measured in isolation, the task's modules take 11.0 s against 6.2 s before the task, and the commit before head, which differs by one test and four timing rows (under 0.1 s), measured 104.8 s. The overrun looks like machine load, not this change. Fix: re-run 'yanf check --task T-059' on an idle machine before merge. If time has to come down, the cheapest cut is the timing test in test_hostcli.py (2.4 s, 44 rows of 100,000 characters): fewer rows of the same kind, or 60,000 characters.
- [low] docs/design.md:465 and plugins/yanf/lib/yanf/hostcli.py:89 — the JSON escape example is written as the decoded accented letter, not as the six-character backslash-u escape that the lookbehind matches, so the sentence describes the wrong thing. Fix: write the escape itself.

## Review Guide

- plugins/yanf/lib/yanf/hostcli.py:122-129: redact and check_body now use different query patterns. A query value in host output is replaced only up to its first quote, backslash or angle bracket (the owner-approved deviation from R2); everything redact leaves visible is still refused in an outgoing body. Confirm the residual in host output and error text is acceptable.
- plugins/yanf/lib/yanf/hostcli.py:144: the authorization header pattern uses conditional groups and takes escape pairs whole in an unquoted value. One residual was left as it was before this task and is documented in design section 7: an unquoted Digest value runs to the end of the line, which in one-line JSON from a host can take the rest of the reply. Reads that must parse other people's text use the unredacted parse path (T-058).
- plugins/yanf/lib/yanf/hostcli.py:180 and :208: the PEM pattern runs first and spans BEGIN to END only over base64, whitespace and backslashes; with no matching END it takes the base64 lines right after the header. A key with header lines after BEGIN loses only its BEGIN line in host output (an outgoing body is refused on the header).
- plugins/yanf/lib/yanf/hostcli.py:96: the existing URL-userinfo pattern is quadratic on long hyphenated text and redact on host output has no size cap. It is not changed here and is filed as I-038; worth deciding how soon it is fixed, since every host reply goes through redact.
- docs/cli.md (around line 390) still lists only the old refused formats; T-062's scope and acceptance criteria now include it, so that PR should not merge without it.
