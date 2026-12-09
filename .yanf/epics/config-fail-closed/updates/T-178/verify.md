---
task: T-178
result: PASS
created: 2026-12-09T18:03:50Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/config-fail-closed/updates/T-178/check.json
checks_passed: true
unchecked: false
commit: 9aca7f302cd6dfd604d6007737edc9068fd2452f8bb72e8dbca98525c64bc546
---

# Verify T-178: PASS

## Summary
All four acceptance criteria are proven by tests/test_role_new_header.py and the passing check at 9aca7f3. role new now parses the text it built and checks the binding before any mkdir or write. init parses the template text before writing yanf.toml or .yanf/. A QA probe in a scratch project (a [roles] header inside a multiline string under the real [roles]) reached the branch where the text parses but the binding is missing: it exits 1 roles-header and writes nothing. That branch has no test of its own.

## Findings
- [low] tests/test_role_new_header.py — the branch where the text parses but the binding is missing (roles.py:81) has no test. All five header forms fail at the parse step, so removing the binding check would fail no test. The branch is reachable: a plain [roles] followed by a multiline string that has a line starting with [ inside it (e.g. note = """\n[roles]\n"""). Fix: add that form as a sixth case.
- [low] plugins/yanf/lib/yanf/cli.py:69 — the edit introduced 'root =Path(' (missing space). Fix: restore 'root = Path('.
- [low] plugins/yanf/lib/yanf/cli.py:67 — 'import tomllib' is inside cmd_init because the task limits the edit to that function's body (T-071 overlap). Move it to the top of the module once T-071 lands.
- [low] plugins/yanf/lib/yanf/roles.py:86 — in the multiline-string case the message says the roles table 'isn't a plain [roles] header', but it is one. The fix by hand still works, so this only affects the wording.

## Review Guide

- plugins/yanf/lib/yanf/roles.py:64-95: the check accepts only parsed roles[slot] == local:<slot>. Confirm that refusing every other case, with no partial write, is the behavior you want before T-158 (which uses bad-config for its parse check) lands on the same function.
- plugins/yanf/lib/yanf/cli.py:66-82 (cmd_init): with the shipped template the new parse never fires; it is only reached by patching template_path. Check that exit 2 bad-config, rather than 1, is right for a broken template.
- Merge order with T-158, T-084 and T-071: all of them edit roles.py or cli.py. Whichever lands second must keep the roles-header code for the header case (task notes).
