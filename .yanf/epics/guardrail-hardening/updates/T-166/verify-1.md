---
task: T-166
result: FAIL
created: 2026-12-09T01:44:04Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/guardrail-hardening/updates/T-166/check.json
checks_passed: true
unchecked: false
commit: edf8ab68660885c2badf8ec1b66e0fce5eee236f08eee927c885494356806ff1
---

# Verify T-166: FAIL

## Summary
Two edits that main denies are now allowed (a long number in frontmatter, and a .yanf directory that is a link out of the project), and the in-place sed and link parts of item 3 are not met. Judged by reading: the installed hook refused the probe scripts, so no finding here was run. Checks pass at edf8ab6 (clean tree), and the diff is within scope.

## Findings
- [high] plugins/yanf/lib/yanf/hooks.py:1996 — _meta catches only YanfFail, but the frontmatter parser calls int() on any digit string, and Python raises ValueError over 4300 digits. The hook then fails open, so an edit that adds such a line can change a report verdict, its commit (main denied that) or an artifact status; a second edit can remove the line the same way. Treat every parse error as unparseable. Fix in T-166 (read, not run).
- [high] plugins/yanf/lib/yanf/hooks.py:1923 — when .yanf is a link out of the project, _project_parts returns None and kind is None, so edits to the check evidence and to a report commit are allowed; main denied both by resolving the state directory. Fix in T-166 (read, not run).
- [high] plugins/yanf/lib/yanf/hooks.py:1744 — link targets are recorded with tree=False, so a link made from a state directory, or placed over one, is not denied, although item 3 asks for it. A command can link .yanf and then append to the log through the new name, which does not exist yet when the hook resolves it. Fix in T-166 (read, not run).
- [high] plugins/yanf/lib/yanf/hooks.py:1754 — in-place sed with the script attached to its option (short -e or -f, or the long expression or file option with =) is not seen as having a script, so the first file is dropped as if it were the script and no target is left. A task file, the log and yanf.toml can be edited; the acceptance criterion is not met. Fix in T-166 (read, not run).
- [medium] plugins/yanf/lib/yanf/hooks.py:584 — the zsh clobber redirects with an exclamation mark are read as writing to a file named !, so the real target is missed. Claude Code runs zsh here. Fix in T-166 (read, not run).
- [medium] plugins/yanf/lib/yanf/hooks.py:2048 — a duplicate commit line above the real one in a report was denied on main and is now allowed. The last line wins in the parser, so it has no known effect, but the task says no rule is loosened. Fix in T-166 (read, not run).
- [medium] plugins/yanf/lib/yanf/hooks.py:1790 — changes of directory are followed only through the first 8 candidates, so the real directory is lost at the fifth relative cd in a row (not the seventh), and a relative target there is allowed. cd behind builtin, cd with an unlisted option and zsh chdir are not followed at all. Anything not followed should count as lost, and lost should deny a relative target. Fix in T-166 (read, not run).
- [medium] plugins/yanf/lib/yanf/hooks.py:1748 — state paths fed through xargs to an in-place editor give no target. Fix in T-166 (read, not run).
- [medium] plugins/yanf/lib/yanf/hooks.py:1741 — cp with -t makes n squared targets, each resolved from up to 32 directories, against a 30 second hook timeout. Not timed. Fix in T-166.
- [medium] tests/test_hooks_state.py:675 — the criteria ask for each denied row by absolute and by relative path; outside the writer table the shell rows are mostly relative only, and there are no rows for an attached sed script or for links to directories. Fix in T-166.
- [low] plugins/yanf/lib/yanf/hooks.py:1738 — the long target-directory option of cp, and a directory attached to -t, are dropped as options, so a recursive copy into .yanf that way is missed. Fix in T-166 (read, not run).
- [low] plugins/yanf/lib/yanf/hooks.py:1856 — os.path.realpath is called unguarded here (line 1817 guards it), so a cd to a name Python cannot encode raises and the hook fails open. Fix in T-166 (read, not run).
- [low] plugins/yanf/lib/yanf/hooks.py:2080 — in a conflicted file, a status line found only in the body counts as a status the file held. Intake.
- [low] plugins/yanf/lib/yanf/hooks.py:149 — intake, none loosened by this task: moving yanf.toml away turns every hook off; writers and cd inside a quoted shell string are not read; removing state, or copying or unpacking into the project root; edit replay may differ from the real tool (not verified).

## Review Guide

- plugins/yanf/lib/yanf/hooks.py _report_violation and _artifact_violation: an internal error here allows the edit. Decide whether these rules should fail closed.
- plugins/yanf/lib/yanf/hooks.py _state_write_targets and _work_dirs: this is a list of known ways to write. Judge where the list should stop and what is left to intake and T-171.
- plugins/yanf/lib/yanf/hooks.py _project_parts and _edit: every edit rule now depends on file identity. Look at links, case and the second macOS mount path.
- Changed test rows, as the task lists: tests/test_hooks.py line 72 (the merge reason gains the version) and line 202 (a nested yanf.toml now asks); tests/test_hooks_evidence.py line 137 (creating a report is denied) and line 179 (an in-place edit of a report is denied).
