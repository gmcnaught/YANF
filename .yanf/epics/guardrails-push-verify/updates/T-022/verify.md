---
task: T-022
result: PASS
created: 2026-12-03T16:21:24Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-022/check.json
checks_passed: true
unchecked: false
commit: d702d6b842a38412f172e6ee648e687cd3770d9f64d9e206fea0bf9f3ba0ca08
---

# Verify T-022: PASS

## Summary
Docs match the merged code. Checked hooks.py (push form, opts, protected dst, builtins, pipe/substitution filters, fallback, config and config-file denials, evidence denials, fail-closed push check), cli.py check/review record, lifecycle in-pr (origin may be an ancestor), forge/open.py and hostcli.push (V pushed, no -u; restack keeps -u; ancestor L=V/L=O rule). Ran 45 Bash and 7 Edit cases through hooks.handle: all as documented, including 'git config push.negotiate true' then 'git push origin refs/heads/B:refs/heads/B' (allowed) and fail-closed vs fail-open. Rollback steps match PUSH_CHECK_FAILED. design.md §8 states the owner's decision (hook is defense in depth, Protect Main ruleset is the control) and points to I-016. All T-022 doc notes covered; nothing claims M3 done; anchors resolve. Findings are low wording nits.

## Findings
- [low] docs/cli.md 'Verify is bound to a commit': 'Outside a git project nothing below refuses' is not true for yanf forge open, which refuses not-verified when the report has no commit (forge/open.py:119-122), and that is always the case when is_git_project is false (e.g. a YANF root in a monorepo subdirectory). Reword, and consider an intake item for the code path.
- [low] docs/design.md §8: 'branch protection covers them' overstates it; per I-016 the ruleset protects main only, and the residuals can still attach push options to other branches. The Merge row's 'approved by a person' is enforced by people merging (agents are denied merges); the ruleset requires 0 approvals.
- [nit] docs/cli.md push rule: 'git is the command itself, with nothing before it' leaves out the shell reserved words _lead skips (if, then, !, time, while…); 'time git push origin a:b' is allowed. Git config: 'or whose key the shell builds' applies only where git runs as a command.
- [nit] docs/cli.md advance row: 'at the branch's local tip and on origin' is loose (origin may be absent or an ancestor); the linked section is exact. Follow-up outside scope: CLAUDE.md still says yanf hook fails open, with no mention of the fail-closed push check.

## Review Guide

- docs/cli.md 'The push rule' and 'When a hook fails': the allowed form, fallback and rollback, which agents and people will follow
- docs/design.md §8 Merge row and the 'Push guardrails are defense in depth' paragraph: the owner's decision and I-016
