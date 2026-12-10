---
task: T-177
result: PASS
created: 2026-12-09T19:01:42Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/config-fail-closed/updates/T-177/check.json
checks_passed: true
unchecked: false
commit: 2703017e4ed884bcfc415b443ee665055f3210bbacfa0cc14aebba88ade620d9
---

# Verify T-177: PASS

## Summary
All 12 acceptance criteria proven by tests/test_hooks_bad_config.py (29 tests) and check.json at 2703017 (validate, components, test, hygiene). Reviewer reran the hook tests (61 OK). Live subprocess probes of yanf hook pre-tool-use: valid and syntax-error, non-UTF-8 and gates=3 files all exit 0 with valid JSON. For the broken files: Bash ls and Edit src/x.py denied, Edit of the control yanf.toml (and yanf.toml/) asks, Read and a null tool_input give the expected results, hook-errors.log stays empty. The diff stays within scope (hooks.py and the new test file), _bad_config and _is_repair can't raise, and other errors still fail open with a log entry. Risk high is right.

## Findings
- [low] [design] plugins/yanf/lib/yanf/hooks.py:344-348 — _task_scope swallows every YanfError from Repo.find, bad-config included, so a future bad-config there would drop the scope ask (allow) instead of denying. Today nothing raises one on that path. Follow-up: narrow the except to not-found and re-raise bad-config.
- [low] [behavior] plugins/yanf/lib/yanf/hooks.py:261 (pre-existing, unchanged) — with a valid config, an Edit naming YANF.TOML on a case-insensitive filesystem (macOS) gets no decision instead of the yanf.toml ask. The name check is case-sensitive; seen in a live probe. Under bad-config the same call is denied, which is stricter. Follow-up intake: compare resolved paths with os.path.samefile or a case-folded name.
- [low] [docs] CLAUDE.md hook rule, docs/cli.md hook table, docs/design.md — still say hooks fail open. PRD R10 is T-179, which depends on T-177. Ship them together.
- [low] [ops] The rollback escape for a false bad-config (claude plugin disable yanf@yanf, then a restart) was not exercised live. A project that enables yanf in its own settings needs the disable at project scope. Covered by the epic's post-release smoke test and T-179's docs.

## Review Guide

- Stack: this PR is the top of the stack. Merging it also merges #194 (T-176), which must not land alone. Release nothing between them. T-179's docs follow before the release.
- plugins/yanf/lib/yanf/hooks.py handle(): the split between find_root_from (no-config, no decision) and Config.load (bad-config, fail closed). Confirm the lockout scope is what you want: a broken yanf.toml in a parent folder (for example ~/yanf.toml) now blocks agents in every project below it.
- plugins/yanf/lib/yanf/hooks.py _is_repair: the only ask under bad-config is a path that resolves to the control yanf.toml. Symlinks resolve both ways (a worktree link to the control copy asks). Check that you accept this as the repair path, since ask is the person's only gate on that edit.
- Rollback: a false bad-config on a valid file exits 2 for every yanf command too. The escape is the plugin disable or a reinstall of the previous release. Run it in the post-release smoke test.
