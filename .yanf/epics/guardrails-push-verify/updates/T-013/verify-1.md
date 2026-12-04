---
task: T-013
result: FAIL
created: 2026-12-03T05:11:39Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-013/check.json
checks_passed: true
unchecked: false
---

# Verify T-013: FAIL

## Summary
FAIL: two confirmed false allows to main remain, one a loosening vs the old hook. Fixes 1, 3, 4, 5 and 6 hold and are pinned by tests (mutants killed); fix 2 works but its mutants survive. All ACs map to tests, old test_hooks denies still deny, everyday commands (diff, log, status, add, commit, merge, merge-tree, yanf commit, yanf forge open, config push.negotiate) stay allowed, fail-closed is limited to the push-check, rollback steps are in the task, check evidence passes at 2a3e68b (67.6s).

## Findings
- [high] plugins/yanf/lib/yanf/hooks.py:_unaccounted_push/_message_words - the commit/tag/merge -m exemption applies even when a wrapper re-parses the words as shell (eval; also watch, ssh, tmux join args into a script). eval + commit -m with a message holding a newline and then a main-branch push-command is allowed and runs; the old hook denied the newline form, so this loosens it (oracle: main updated). Fix: no -m exemption when anything before the commit word re-parses its arguments, or exempt only a git word that leads its simple command.
- [high] hooks.py:_subcommand_violation + _unaccounted_push - echo the push-args | xargs, with the bare git word last, is allowed: the no-subcommand case only checks for a following substitution, and R4 only counts push-words after the first git word. Oracle: main updated. The old hook also allowed it, but R1 names xargs and the PRD abuse rule says a wrapper cannot hide a push-command. Fix: deny a bare git word (no subcommand) after xargs/parallel/find -exec, or count push-words anywhere when such a call exists.
- [medium] hooks.py fallback - an accounted commit message piped back into a shell (commit --allow-empty -m with the push-command text, then log -1 --format=%B piped to sh) is allowed and updates main (oracle). Fix: drop the message exemption when the same command pipes into sh/bash/eval/xargs.
- [medium] tests/test_hooks_push.py - harness fix 2 is not pinned: making _FUNC_DEF never match, or removing eval from _SHELL_DEFS, survives the whole suite, because the review cases are also denied by the quoted-subcommand rule. Add cases whose only deny reason is the definition, e.g. a spaced function def whose body runs env -S, and eval of a variable followed by an allowed-form push-command.
- [low] hooks.py:_subcommand_violation runs on every git word, so non-git commands that take git as an argument are denied with a Push denied reason: grep -rn git followed by a quoted path, rg -n git with a quoted dir. Fail-safe but noisy and misleading; consider limiting it to calls that lead their simple command.
- [low] hooks.py:_git_dirs - the .resolve() calls are not load-bearing (removing them keeps test_symlinked_gitdir green, since the OS follows the symlink). Harmless; note only.

## Review Guide

- hooks.py:_unaccounted_push: the message exemption is the riskiest piece; decide whether it should ever apply when eval-like wrappers or a pipe into a shell are present
- hooks.py:_calls: git words used as data (xargs input, grep patterns) - decide the intended policy for a git word with no subcommand and for non-leading git words
- hooks.py:_bash: fail-closed scope is correct (only the push-check raises to deny; Edit and the outer handler still fail open) - confirm the lockout reason text matches the rollback in the task
