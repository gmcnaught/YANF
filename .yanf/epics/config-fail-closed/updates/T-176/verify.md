---
task: T-176
result: PASS
created: 2026-12-09T18:45:14Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/config-fail-closed/updates/T-176/check.json
checks_passed: true
unchecked: false
commit: aca1982de222b8ef211f1fa3df7171dd802c470bb2fef632360ac1677fc2b8cc
---

# Verify T-176: PASS

## Summary
All six acceptance criteria are proven by tests/test_config_fail_closed.py (19 tests, run again here) and by yanf check at aca1982 (full suite passes, so no fixture config is rejected). The diff stays inside the task scope. The BOM fix is correct: a leading UTF-8 BOM loads, a UTF-16 BOM is bad-config (not UTF-8), a BOM later in the file is bad-config (not valid TOML), and the offset counts the BOM. Only UnicodeDecodeError is caught; OSError still propagates. Release condition: this PR loosens the hook if it reaches main without T-177.

## Findings
- [medium] plugins/yanf/lib/yanf/hooks.py:85-86 (unchanged) - this would be [high] if merged alone. The hook treats every YanfError from Config.load as 'not a YANF project'. A top-level key with the wrong type that main tolerates (forge, pm, feedback, git) then turns every hook rule off instead of leaving the rules on; the harness step reproduced this with forge = 3. hooks.py is outside this task's scope, and T-177 (depends_on T-176) fixes it. No test covers the hook with only T-176 applied. This is acceptable only because the two ship together; the review guide makes that a merge blocker.
- [low] plugins/yanf/lib/yanf/config.py:16-18 - the comment says the PreToolUse hook turns bad-config into a denial; that holds only after T-177 lands.
- [low] tests/test_config_fail_closed.py:133-137 - tracker_choices reads argparse private _actions; it is the only way to iterate the choices, and it breaks loudly if argparse changes.
- [low] yanf.toml:84 - no qa feedback suite exists, so QA evidence is the unit suite only (readiness, not this task).

## Review Guide

- Merge order: this PR must NOT merge without T-177 (stacked on it). Alone, a wrong-typed forge/pm/feedback/git turns all hook rules off where main kept them on. Merge both together and cut no release between them.
- PR description: it must state the correction to PRD R1. forge is checked as a string, not a table, because every config writes forge = "github" and a table check would make every project fail closed.
- plugins/yanf/lib/yanf/config.py TOP_LEVEL_TYPES: after T-177, every key listed here is a project-wide lockout if some valid hand-written yanf.toml uses another type. Confirm the list matches what real installed configs contain, not just shipped ones.
- plugins/yanf/lib/yanf/config.py Config.load BOM handling: confirm that accepting only a leading UTF-8 BOM, while rejecting UTF-16, is the intended policy for editors that write UTF-16.
