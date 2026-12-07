---
task: T-039
result: PASS
created: 2026-12-07T00:35:10Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/forge-open-fixes/updates/T-039/check.json
checks_passed: true
unchecked: false
commit: 490f3c83d028a60ae87546cfd7ae18c0a452fc3bff091882b152303fd61ad082
---

# Verify T-039: PASS

## Summary
All 11 acceptance criteria have passing tests in tests/test_forge_open_note.py (35 tests, rerun green); check passed at head 490f3c8. Note written only for the five R8 codes via the run/_run entry point, redacted at write and render, deleted on any successful open; inbox open-failed item sorts with restack-conflict; next holds only that task's ship action and adds yanf inbox to next. Scope matches; no existing test modified. Harness engineer's medium on the note writer reproduced only with a patched path, so rated low.

## Findings
- [low] plugins/yanf/lib/yanf/forge/open.py:106 — tmp.unlink(missing_ok=True) inside except OSError is unguarded. Reproduced by patching lifecycle.open_note_path under a regular file: NotADirectoryError escapes cli.main and --json prints no JSON. Not reproduced unpatched: every note code is raised after verify.md was read from the same updates/T-NNN directory, and a read-only directory (0o500) returns the original needs-person JSON. Fix: contextlib.suppress(OSError) around the unlink, plus a test expecting exit 1 and the original code.
- [low] plugins/yanf/lib/yanf/lifecycle.py:176-180 — open_failure returns a value for any status but done/discarded: an in-progress, open or blocked task with an unreadable note (or a current readable one) shows open-failed, and the suggested rerun fails bad-state without clearing it. Consider limiting the item to in-verify/in-pr, or naming deletion of the note in the action.
- [low] plugins/yanf/lib/yanf/inbox.py:121 — the render-time hostcli.redact of a note's message has no test of its own (a hand-written note with a credential URL).

## Review Guide

- plugins/yanf/lib/yanf/lifecycle.py open_failure/held_ships and next_actions: an unreadable note holds the ship action until a successful open, done/discard, archiving or deleting the file by hand. Confirm that hold-by-default is the wanted trade-off for the conductor.
- plugins/yanf/lib/yanf/forge/open.py run/NOTE_CODES: every needs-person, host-error, push-* or unsafe-push raised anywhere in _run (including T-041/T-042's new native-stack failures) now leaves a note automatically; check those tasks' codes are ones a person should see in the inbox.
- plugins/yanf/lib/yanf/cli.py cmd_next: data stays a list and only next gains yanf inbox (stage None or ship). Check the /yanf:run conductor reads next when data has no ship action, so it reports the held task instead of stopping silently.
- plugins/yanf/lib/yanf/forge/open.py _write_note and inbox.py _open_failed_item: the security boundary is hostcli.redact on host stderr (remote URLs, tokens); the note is written only under the task's updates directory.
