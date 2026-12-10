---
task: T-179
result: PASS
created: 2026-12-09T19:14:01Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/config-fail-closed/updates/T-179/check.json
checks_passed: true
unchecked: false
commit: 32e527417243e456e78da715d2570a230d6bb08f7f1c7ae52ff577cc71af6728
---

# Verify T-179: PASS

## Summary
Docs-only change at 32e5274 matches hooks.py and config.py on the branch: an internal error fails open into hook-errors.log; a yanf.toml that exists but doesn't load (bad TOML, not UTF-8, wrong-typed top-level key; BOM accepted; forge a string) fails closed: PreToolUse denies Bash, Edit, Write, MultiEdit, NotebookEdit; an Edit/Write/MultiEdit of the control checkout's yanf.toml asks; a worktree copy is denied; SubagentStop and Read/Grep/Glob get no decision; a parent-folder yanf.toml applies only where no nearer file exists (find_root returns the nearest). AC1-AC5 met: each grep hit for 'fails open' is qualified, all three files describe the case, cli.md has the repair steps, exit 2 bad-config and the escape, and the diff touches only the named sections. check.json PASS at 32e5274 with a clean tree. CLAUDE.md keeps the rule against weakening hooks and doesn't suggest working around a denial. No qa suite; QA used T-177's tests (test_hooks_bad_config.py, test_config_fail_closed.py). Risk medium is right.

## Findings
- [low] [accuracy] docs/cli.md:1259-1263 — the escape names user or project scope only; claude plugin disable auto-detects the scope and also has a local scope (.claude/settings.local.json). Not run here. Fix: mention --scope, or add local.
- [low] [accuracy] docs/cli.md:1256-1257 — 'Any yanf command in a terminal ... exits 2 bad-config': yanf init exits 1 'exists' and yanf hook speaks the hook protocol. This wording comes from the task. Fix: 'any command that reads yanf.toml, such as yanf status'.
- [low] [consistency] docs/cli.md:1170 — the hook table row 'Ask before editing yanf.toml (control checkout or a task worktree)' has no qualifier: while the file doesn't load, the worktree copy is denied. The section below explains this; a pointer from the row would help.
- [low] [follow-up] .yanf/prds/config-fail-closed.md:66 — PRD R1 lists forge among the tables; the code and these docs say string. Out of this task's scope; a person corrects the approved PRD.
- [low] [readiness] yanf.toml [feedback] — no qa suite; the behavior evidence is unit tests of the hook, not an end-to-end run against the installed plugin.

## Review Guide

- CLAUDE.md:35-39: the hook rule every agent reads. Confirm the wording (deny, with an ask only for the control checkout's yanf.toml) is what you want agents to take in; the Don't section is unchanged.
- docs/cli.md 'If a valid yanf.toml is rejected': documents how to turn off all YANF enforcement (claude plugin disable yanf@yanf). It's for the person's terminal, and the agent's Bash is denied while the file doesn't load. Neither the command nor the scope wording was run at runtime.
- docs/cli.md parent-folder bullet: a broken ~/yanf.toml blocks agents in non-YANF projects below it. This matches find_root (nearest file wins) and test_a_broken_file_in_a_parent_folder_denies_below_it; decide whether the doc should warn more strongly.
- Stack: merging this PR merges #194 and #198 (T-177's fail-closed code in hooks.py and config.py). Review those diffs for the behavior; this PR only describes it.
