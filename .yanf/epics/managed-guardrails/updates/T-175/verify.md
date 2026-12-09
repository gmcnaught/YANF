---
task: T-175
result: PASS
created: 2026-12-09T03:23:38Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/managed-guardrails/updates/T-175/check.json
checks_passed: true
unchecked: false
commit: d2fb1de9078a239c9d6e13288e18100ab0bc6c1b9e56431076690118baecacf1
---

# Verify T-175: PASS

## Summary
PASS at d2fb1de; the earlier blocking finding is fixed. Criteria: (1) hooks.py is 332 lines with no shell reader, command parser or settings rule. (2) Kept hook tests pass; the harness engineer compared their assertions with main's at ca8c135; looser decisions are in the guide. (3) Mistaken denials now allowed and (4) merge and approval commands still denied to subagents, chat approval still allowed: test_hooks.py and test_chat_approvals.py. (5) pre-commit passes on the branch and fails on a planted key, conflict marker and broken TOML, and (6) CI's scan command fails on a committed planted secret: run here and in test_hooks_tools.py. (7) yanf commit and forge restack work with the hooks installed: tested in temporary projects, not in the control checkout itself. (8) Settings are valid and stop none of the conductor's commands: tested against a model of the documented matching. (9) The check passed in 81 s at this commit; its hygiene entry starts at merge, and was run by hand here; the missing-tool message is tested. (10) No document found claiming a removed denial. Scope covers all 25 changed files. Pending, not failures: the hygiene job on GitHub and the permission rules in a live session.

## Findings
- [low] plugins/yanf/lib/yanf/readiness.py:136 — hygiene passes whenever a CI file mentions pre-commit, without looking for the secret-scan command. Item 7 asks only whether CI runs a pre-commit config, so this meets it; the init skill and the fix text name both commands.
- [low] yanf.toml:101 — for intake: the CI workflows and .pre-commit-config.yaml now hold guardrails, but no impact rule covers them, so a later task that weakens them is not routed to the harness engineer.
- [low] CLAUDE.md:24 — on this branch it still says standard library only; the replacement is uncommitted in the control checkout and out of this task's scope.
- [low] .pre-commit-config.yaml:13 — for intake, from the harness engineer: a Markdown heading underlined with exactly seven equals signs fails check-merge-conflict, and yanf check needs the network once to fetch the hooks.

## Review Guide

- Looser, branch updates: the hook no longer refuses sending commits to main or the base branch, forced, mirrored, tag or delete forms, forms without an explicit destination, or any of these behind wrappers, nor refuses when the base branch is unknown. Held instead by the Protect Main ruleset (read during this review: pull request required, no forced update or deletion, no bypass actors) and, for the usual spellings, .claude/settings.json. The ruleset requires zero approving reviews, so your review before merging is the control. In other projects only the host's own protection holds this.
- Looser, reading git commands and settings: aliases and non-builtin subcommands, unknown global options, output piped or substituted into other programs, and settings changed by option, environment variable, command or file edit are all allowed. Nothing replaces these rules directly; the ruleset limits what they could do to main.
- Looser, check evidence and errors: hand edits of the check evidence or of a verify report's commit field are allowed, held by CI's required test (3.11) and test (3.13). An internal hook error no longer refuses git commands; every rule now fails open and logs.
- Not looser: merge commands, the approval command (chat approvals stay main conversation only), approval fields, lowered ratings, the audit log, yanf.toml, planning roles, task scope, skipped checks and subagent-stop.
- When it takes effect: the hook deletions only when a release is installed; the permission rules, pre-commit config and CI jobs at merge. After merge, add hygiene to the ruleset's required checks; GitHub's secret protection is already on.
