---
task: T-175
result: FAIL
created: 2026-12-09T03:19:23Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/managed-guardrails/updates/T-175/check.json
checks_passed: true
unchecked: false
commit: db7a1d648b3646aea489d1f70113d3c879c38fcaa7d8bd9a58f95513236e8479
---

# Verify T-175: FAIL

## Summary
At db7a1d6 this repository's acceptance criteria are met and both harness-engineer findings are fixed. One defect in plan item 7 blocks: the pre-commit setup that /yanf:init offers other projects never scans committed files for secrets, although the skill says maintained tools do. Small fix in two in-scope files. Scope covers all 25 changed files. Pending, not failures: the hygiene job on GitHub and the permission rules in a live session.

## Findings
- [medium] plugins/yanf/skills/init/SKILL.md:56 — the offered config has only the staged-changes gitleaks hook, and the skill wires it as 'pre-commit run --all-files' in the feedback checks and in CI, with no git hooks installed. On committed files that command scans nothing: tests/test_hooks_tools.py:117 asserts it exits 0 with a committed token. A person who accepts the offer gets no secret scan, and readiness then reports hygiene as pass. Fix: add this repository's gitleaks-dir manual-stage hook to the offered config and its CI command to the advice, and name that command in the readiness fix text (plugins/yanf/lib/yanf/readiness.py:138).
- [low] yanf.toml:101 — for intake: the CI workflows and .pre-commit-config.yaml now hold guardrails, but no impact rule covers them, so a later task that weakens them is not routed to the harness engineer.
- [low] CLAUDE.md:24 — on this branch it still says standard library only; the replacement is uncommitted in the control checkout and out of this task's scope.
- [low] .pre-commit-config.yaml:13 — for intake, from the harness engineer: a Markdown heading underlined with exactly seven equals signs fails check-merge-conflict, and yanf check needs the network once to fetch the hooks.

## Review Guide

- Looser, branch updates: the hook no longer refuses sending commits to main or the base branch, forced, mirrored, tag or delete forms, forms without an explicit destination, or any of these behind wrappers, nor refuses when the base branch is unknown. Held instead by the Protect Main ruleset (read today: pull request required, no forced update or deletion, no bypass actors) and, for the usual spellings, .claude/settings.json. The ruleset requires zero approving reviews, so your review before merging is the control. In other projects only the host's own protection holds this.
- Looser, reading git commands and settings: aliases and non-builtin subcommands, unknown global options, output piped or substituted into other programs, and settings changed by option, environment variable, command or file edit are all allowed. Nothing replaces these rules directly; the ruleset limits what they could do to main.
- Looser, check evidence and errors: hand edits of the check evidence or of a verify report's commit field are allowed, held by CI's required test (3.11) and test (3.13). An internal hook error no longer refuses git commands; every rule now fails open and logs.
- Not looser: merge commands, the approval command (chat approvals stay main conversation only), approval fields, lowered ratings, the audit log, yanf.toml, planning roles, task scope, skipped checks and subagent-stop.
- When it takes effect: the hook deletions only when a release is installed; the permission rules, pre-commit config and CI jobs at merge. After merge, add hygiene to the ruleset's required checks; GitHub's secret protection is already on.
